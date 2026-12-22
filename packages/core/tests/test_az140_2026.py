"""Arizona Form 140, 2026 (Phase J JS7a): the blank whose widgets were not re-laid for its new rows.

ADOR's 2026 face re-letters page 6 and adds rows on pages 3, 5 and 6, but its widgets keep their old places and
names. So a widget's NAME no longer says its row (P-032), and seven printed rows have no widget at all. These tests
hold each lettered key to the letter printed beside its widget on the pinned blank, and keep the widget-less rows out
of the map. The blank tests are network-marked: the blank comes from the shared cache, or from azdor.gov.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from taxfill_core.calc import state_tax
from taxfill_core.fetch import OfflineFetchError, fetch_pack_blank
from taxfill_core.filler import fill_form
from taxfill_core.schemas.formpack import load_pack
from taxfill_core.verify import verify_form

REPO = Path(__file__).resolve().parents[3]
PACK_PATH = REPO / "formpacks" / "states" / "az" / "2026" / "az140" / "pack.yaml"
KNOWLEDGE_PATH = REPO / "knowledge" / "states" / "az" / "2026.yaml"
SHA256 = "a3b2f4d65000028cefca4d29a86c169dd5d2e7e874dda1e47c6e0ab1963c02fe"

IDENTITY = {"tp_first_name_and_initial": "TAYLOR F", "tp_last_name": "DEMO", "tp_ssn": "999887777"}

# page 6: printed row letter -> the widget on it, whose own name says another letter for most rows
PAGE_6_ROWS = {
    "A": "6A", "AA": "6B", "B": "6C", "BB": "6D", "C": "6E", "D": "6F", "E": "6G", "F": "6H", "G": "6I", "H": "6J",
    "I": "6K", "J": "6L", "K": "6M", "L": "6N", "M": "6O", "O": "6P", "Q": "6Q", "R": "6R", "S": "6S", "T": "6T",
    "U": "6U", "V": "6V", "W": "6W",
}
NO_WIDGET_ROWS = {3: {"8C"}, 5: {"U"}, 6: {"N", "P", "X", "Y", "Z"}}
STRADDLING = {5: {"T"}}  # the widget "5T" lies across the S/T rule: left unmapped


@pytest.fixture(scope="module")
def pack():
    return load_pack(PACK_PATH)


@pytest.fixture(scope="module")
def blank(pack):
    try:
        return fetch_pack_blank(pack)
    except OfflineFetchError as exc:
        pytest.skip(f"cache empty and network unreachable: {exc}")


def _row(line: str) -> str:
    """The printed row a lettered key claims: "os_AA_141az_k1" -> "AA", "oa_Fa_..." -> "F(a)"."""
    letters = line.split("_")[1]
    match = re.fullmatch(r"([A-Z])([a-c])", letters)
    return f"{match[1]}({match[2]})" if match else letters


def _widget_rects(blank: Path, page_no: int) -> dict[str, tuple[float, float, float, float]]:
    from pypdf import PdfReader  # noqa: PLC0415

    out = {}
    for ref in PdfReader(blank).pages[page_no - 1].get("/Annots") or []:
        annot = ref.get_object()
        if annot.get("/Subtype") == "/Widget" and "/T" in annot:
            out[str(annot["/T"])] = tuple(float(v) for v in annot["/Rect"])
    return out


def _printed_rows(blank: Path, page_no: int, label_x: tuple[float, float],
                  box_x: tuple[float, float]) -> dict[str, tuple[float, float]]:
    """Printed row label -> (bottom, top) of its amount box, read from the page's own text and rules."""
    import pypdfium2 as pdfium  # noqa: PLC0415

    document = pdfium.PdfDocument(str(blank))
    page = document[page_no - 1]
    text = page.get_textpage()
    labels = []
    for index in range(text.count_rects()):
        left, bottom, right, top = text.get_rect(index)
        if label_x[0] <= left and right <= label_x[1]:
            word = text.get_text_bounded(left, bottom, right, top).strip()
            if re.fullmatch(r"[A-Z]{1,2}|[A-Z]\([a-c]\)|\dC", word):
                labels.append((word, (bottom + top) / 2))
    rules = set()
    for obj in page.get_objects():
        left, bottom, right, top = obj.get_bounds() if hasattr(obj, "get_bounds") else obj.get_pos()
        if obj.type == 2 and top - bottom < 2 and abs(left - box_x[0]) < 3 and abs(right - box_x[1]) < 3:
            rules.add(round((bottom + top) / 2, 1))
    edges = sorted(rules)
    rows = {}
    for word, y in labels:
        below = max(edge for edge in edges if edge < y)
        above = min(edge for edge in edges if edge > y)
        assert word not in rows, f"label {word!r} read twice"
        rows[word] = (below, above)
    return rows


def _row_of(rect, rows) -> tuple[str, float]:
    """(row, share of the widget's height inside it) for the row that holds most of the widget."""
    share = {row: max(0.0, min(rect[3], top) - max(rect[1], bottom)) / (rect[3] - rect[1])
             for row, (bottom, top) in rows.items()}
    best = max(share, key=share.get)
    return best, share[best]


def test_the_pack_pins_the_2026_blank_and_maps_no_row_without_a_widget(pack):
    assert (pack.tax_year, pack.pdf_sha256) == (2026, SHA256)
    lines = {f.line for f in pack.fields}
    os_rows = {_row(line) for line in lines if line.startswith("os_")}
    assert os_rows == set(PAGE_6_ROWS) and not os_rows & NO_WIDGET_ROWS[6]
    oa_rows = {_row(line) for line in lines if line.startswith("oa_")}
    assert "S" in oa_rows and not oa_rows & (NO_WIDGET_ROWS[5] | STRADDLING[5])
    assert not [line for line in lines if line.startswith("ws3_8")]
    assert "5T" not in {f.field for f in pack.fields}
    assert not pack.unfillable_lines and not pack.mirrors


def test_page_6_keys_carry_the_printed_letter_not_the_widget_name(pack):
    assert {_row(f.line): f.field for f in pack.fields if f.line.startswith("os_")} == PAGE_6_ROWS


def test_the_two_refundable_credit_boxes_follow_the_print(pack):
    # the 2026 face prints 581 = Form 334 and 582 = Form 349; the widgets are still named one number high
    boxes = {f.line: f.field for f in pack.fields if f.line.startswith("58_credit")}
    assert boxes == {"58_credit_334": "58_2", "58_credit_349": "58_3"}


@pytest.mark.network
def test_every_lettered_key_sits_in_the_box_printed_with_its_letter(pack, blank):
    for page_no, prefix, label_x, box_x in ((3, "ws3_", (436, 456), (456, 529)), (5, "oa_", (455, 482), (483, 556)),
                                            (6, "os_", (455, 478), (478, 551))):
        rows = _printed_rows(blank, page_no, label_x, box_x)
        rects = _widget_rects(blank, page_no)
        claimed = {}
        for f in pack.fields:
            if f.line.startswith(prefix):
                row = f.line.split("_")[1].upper() if prefix == "ws3_" else _row(f.line)
                printed, share = _row_of(rects[f.field], rows)
                assert printed == row and share > 0.75, (f.line, f.field, printed, share)
                claimed[row] = f.field
        left = set(rows) - set(claimed)
        assert left == NO_WIDGET_ROWS[page_no] | STRADDLING.get(page_no, set()), (page_no, left)
        # no widget of the blank covers a row this pack calls widget-less
        for name, rect in rects.items():
            if name not in {"1b", "1c"} and rect[0] > box_x[0] - 12:
                assert _row_of(rect, rows)[0] not in NO_WIDGET_ROWS[page_no], name


@pytest.mark.network
def test_the_widget_5t_straddles_its_rule(blank):
    rows = _printed_rows(blank, 5, (455, 482), (483, 556))
    row, share = _row_of(_widget_rects(blank, 5)["5T"], rows)
    assert row == "T" and share < 0.75, "ADOR re-laid 5T: map oa_T_other_additions to it"


@pytest.mark.network
def test_the_pack_maps_every_widget_name_but_two(pack, blank):
    from pypdf import PdfReader  # noqa: PLC0415

    names = set(PdfReader(blank).get_fields() or {})
    assert names - {f.field for f in pack.fields} == {"cmdPrintForm", "5T"}


@pytest.mark.network
def test_a_made_up_return_fills_and_verifies(pack, blank, tmp_path):
    values = {
        **IDENTITY, "4_filing_status::mfj": True, "12": 120000, "13": 0, "14": 120000, "15": 100, "16": 200, "17": 300,
        "oa_S_special_depreciation_qualified_production": 5000, "18": 5000, "19": 125600, "27": 40, "os_AA_141az_k1": 11,
        "os_T_qualified_tips": 22, "36": 33, "43_deductions::standard": True, "43": 32200,
        "44C_charitable_with_standard": True, "ws3_1c_gifts_cash_or_check": 2500, "ws3_4c_add_1c_3c": 2500,
        "ws3_6c_subtract_5c_from_4c": 2500, "ws3_7c_limit_by_filing_status": 2000, "44": 2000,
        "46": 2283, "48": 2283, "54a": 200, "54b": 50, "54c": 250, "58_credit_334": True, "61": 10, "62": 4, "63": 6,
    }
    filled = tmp_path / "az140.pdf"
    fill_form(pack, values, blank, filled, rehearsal=True)
    report = verify_form(pack, filled, expected=values, rehearsal=True)
    assert report.ok, [c.detail for c in report.assertions + report.relations if c.status == "FAIL"]
    assert {c.status for c in report.relations} == {"PASS"}

    broken = tmp_path / "broken.pdf"
    fill_form(pack, {**values, "19": 125601}, blank, broken, rehearsal=True)
    assert [c.relation for c in verify_form(pack, broken, rehearsal=True).relations if c.status == "FAIL"] == [
        "19 == 14 + 15 + 16 + 17 + 18"]


@pytest.mark.network
@pytest.mark.parametrize("line", ["ws3_8c_smaller_of_6c_7c", "oa_T_other_additions", "oa_U_total_other_additions",
                                  "os_Z_total_other_subtractions", "os_W_total_other_subtractions", "58_credit_308i"])
def test_a_row_without_its_own_box_is_refused(pack, blank, tmp_path, line):
    out = tmp_path / "x.pdf"
    with pytest.raises(ValueError, match=line):
        fill_form(pack, {**IDENTITY, line: 5}, blank, out, rehearsal=True)
    assert not out.exists()


def test_the_knowledge_pack_states_the_2026_figures_and_its_gaps():
    raw = yaml.safe_load(KNOWLEDGE_PATH.read_text(encoding="utf-8"))
    assert (raw["schema_version"], raw["tax_year"]) == (2, 2026)
    assert raw["tax"]["standard_deduction"] == {"single": 16100, "married_filing_jointly": 32200,
                                                "married_filing_separately": 16100, "head_of_household": 24150}
    assert raw["tax"]["flat_rate"] == 0.025
    assert {k: v["amount"] for k, v in raw["tax"]["exemptions"].items()} == {
        "age_65": 2100, "blind": 1500, "other": 2300, "qualifying_parent_grandparent": 10000}
    assert raw["logistics"]["deadlines"]["filing_due_date"] == "2027-04-15"
    # every source is a 2026 ADOR document or the statute: no 2025 page is carried forward
    for row in raw["sources"]:
        assert re.search(r"/FORMS_(?:INDIVIDUAL|CREDIT)_2026_", row["url"]) or row["url"].startswith("https://www.azleg.gov/ars/43/"), row["url"]


def test_the_posted_credit_forms_are_pointers_and_the_forms_settle_the_stale_line_numbers():
    """The 2026 Forms 301 and 309 are posted (FORMS_CREDIT_, not FORMS_INDIVIDUAL_ or FORMS_CREDITS_)."""
    raw = yaml.safe_load(KNOWLEDGE_PATH.read_text(encoding="utf-8"))
    urls = {row["url"].rsplit("/", 1)[-1] for row in raw["sources"]}
    assert {f"FORMS_CREDIT_2026_{form}_{part}.pdf" for form in (301, 309) for part in "fi"} <= urls
    gaps = {gap["about"]: gap["detail"] for gap in raw["gaps"] if "Form 301" in gap["detail"]}
    assert "posted and are pointers only" in gaps["credits"] and "not posted" not in gaps["credits"]
    assert "print line 30" in gaps["sources"] and "print line 60" in gaps["sources"]


def test_the_adoption_limit_and_the_two_subtraction_dates_are_the_statute_s():
    raw = yaml.safe_load(KNOWLEDGE_PATH.read_text(encoding="utf-8"))
    changes = raw["law_changes"]["changes"]

    def the(word):
        [change] = [c for c in changes if word in c["description"]]
        return change, " ".join(q["quote"] for q in change["quotes"])

    adoption, words = the("Adoption expenses")
    assert "Form 140 Line 36" in adoption["affects"] and adoption["modeled"] is False
    assert "$10,000 for married filing jointly" in words and "beginning from and after December 31, 2025" in words
    _, words = the("vehicle loan interest")
    assert "December 31, 2024 through December 31, 2025" in words
    tips, words = the("qualified tips")   # new rows on the 2026 form, not new law
    assert not tips["description"].startswith("New") and "from and after December 31, 2024" in words


@pytest.mark.parametrize("status, base, tax", [
    ("single", 56_100, 1_000), ("married_filing_jointly", 132_200, 2_500),
    ("married_filing_separately", 88_100, 1_800), ("head_of_household", 64_150, 1_000), ("single", 16_100, 0)])
def test_state_tax_uses_the_2026_standard_deduction(status, base, tax):
    assert state_tax("az", base, 2026, filing_status=status).tax == tax
