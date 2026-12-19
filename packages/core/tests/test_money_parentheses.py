"""JX1 (2026-12-19) — negative Form 1040-X amounts in parentheses (``format: money_parentheses``).

"Note. Show any negative numbers (losses or decreases) in column A, B, or C in parentheses." (Instructions for Form
1040-X (Rev. December 2025), Columns A Through C, p. 7); for line 5, "Enclose a negative amount in parentheses."
(Line 5, p. 8). Before JX1 every money line was written with a minus sign, so a decrease in column B printed -600 on a
form that asks for (600). The format is opt-in per pack line: the f1040x packs (2023-2025) carry it on lines 1-15 in
all three columns, on line 19, and (TX1040X-5) on Part I's column B, lines 25 and 27, whose head the face prints "B.
Net change— amount of increase or (decrease)"; every other money line keeps the plain rendering.
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from pypdf import PdfReader

from pdf_fixtures import make_acroform_pdf
from taxfill_core.filler import fill_form
from taxfill_core.schemas.formpack import MONEY_PARENTHESES, PACK_FORMATS, FormPack, PackField, load_pack
from taxfill_core.verify import expected_rendering, normalize_on_disk, parse_money, render_money, verify_form

REPO_ROOT = Path(__file__).resolve().parents[3]
ROOT = "topmostSubform[0]"


def _pack(fields: list[dict]) -> FormPack:
    return FormPack.model_validate({
        "form": "TEST-PAREN", "jurisdiction": "federal", "tax_year": 2025,
        "source_url": "https://www.irs.gov/pub/irs-pdf/test-paren.pdf", "pdf_sha256": "...",
        "acroform_root": ROOT, "fields": fields, "relations": ["3 == 1 - 2"],
    })


PACK = _pack([
    {"line": "1", "field": "Page1[0].f1_1[0]", "type": "money", "format": MONEY_PARENTHESES},
    {"line": "2", "field": "Page1[0].f1_2[0]", "type": "money", "format": MONEY_PARENTHESES},
    {"line": "3", "field": "Page1[0].f1_3[0]", "type": "money", "format": MONEY_PARENTHESES},
    {"line": "4", "field": "Page1[0].f1_4[0]", "type": "money"},
])


def _blank(tmp_path: Path) -> Path:
    return make_acroform_pdf(tmp_path / "blank.pdf", [{"name": f"{ROOT}.{pf.field}"} for pf in PACK.fields])


def _on_disk(pdf: Path) -> dict[str, str]:
    return {name: str(f.get("/V", "")) for name, f in (PdfReader(pdf).get_fields() or {}).items()}


def test_the_format_is_a_known_pack_format_for_plain_money_lines_only():
    assert MONEY_PARENTHESES in PACK_FORMATS
    with pytest.raises(ValueError, match="money_parentheses' is for a plain"):
        PackField(line="1", field="f", type="text", format=MONEY_PARENTHESES)
    with pytest.raises(ValueError, match="money_parentheses' is for a plain"):
        PackField(line="1", field="f", type="money", comb=True, maxlen=9, format=MONEY_PARENTHESES)


@pytest.mark.parametrize(("value", "written"), [
    (-600, "(600)"), (Decimal("-1234.50"), "(1235)"), (-0.4, "0"), (0, "0"), (1200, "1200"),
])
def test_verify_renders_a_negative_amount_in_parentheses(value, written):
    pf = PACK.fields[0]
    assert expected_rendering(pf, value) == written
    assert render_money(value, parentheses=True) == written
    assert render_money(-600) == "-600"                       # the plain rendering is unchanged


def test_a_parenthesised_amount_reads_back_as_the_negative_number():
    pf = PACK.fields[0]
    assert parse_money("(600)") == Decimal(-600)
    assert normalize_on_disk(pf, "(600)") == expected_rendering(pf, -600)
    # a minus sign where the form wants parentheses is a different rendering: an assertion of -600 FAILs against it
    assert normalize_on_disk(pf, "-600") != expected_rendering(pf, -600)
    # a plain money line still reads either spelling as the same number, as before
    plain = PACK.fields[3]
    assert normalize_on_disk(plain, "(600)") == normalize_on_disk(plain, "-600") == expected_rendering(plain, -600)


def test_fill_writes_parentheses_and_verify_passes_the_assertions_and_relations(tmp_path: Path):
    values = {"1": 1000, "2": 1600, "3": -600, "4": -25}
    out = tmp_path / "filled.pdf"
    fill_form(PACK, values, _blank(tmp_path), out)
    disk = _on_disk(out)
    assert disk[f"{ROOT}.Page1[0].f1_3[0]"] == "(600)"
    assert disk[f"{ROOT}.Page1[0].f1_4[0]"] == "-25"          # no format: the minus sign, as before
    report = verify_form(PACK, out, expected=values)
    assert all(a.status == "PASS" for a in report.assertions), [a for a in report.assertions if a.status != "PASS"]
    assert [c.status for c in report.relations] == ["PASS"]     # 3 == 1 - 2 reads (600) as -600


def test_a_minus_sign_on_a_parentheses_line_fails_the_assertion():
    qualified = {pf.line: f"{ROOT}.{pf.field}" for pf in PACK.fields}
    dump = {qualified["1"]: "1000", qualified["2"]: "1600", qualified["3"]: "-600"}
    report = verify_form(PACK, dump, expected={"1": 1000, "2": 1600, "3": -600})
    line3 = next(a for a in report.assertions if a.line == "3")
    assert line3.status == "FAIL"
    assert [c.status for c in report.relations] == ["PASS"]     # the number itself is right


@pytest.mark.parametrize("year", [2023, 2024, 2025])
def test_the_1040x_packs_put_parentheses_on_lines_1_to_15_19_and_part_i_column_b(year: int):
    # TX1040X-5: until 2026-12-19 this test also pinned 25.net_change and 27.net_change as plain, so a drop in
    # dependents printed -1 under the face's "B. Net change— amount of increase or (decrease)".
    pack = load_pack(REPO_ROOT / f"formpacks/federal/{year}/f1040x/pack.yaml")
    columns = {f"{n}{s}" for n in ("1", "2", "3", "4a", "4b", "5", "6", "7", "8", "10", "11", "12", "13", "14", "15")
               for s in ("", ".original", ".net_change")}
    with_format = {pf.line for pf in pack.fields if pf.format == MONEY_PARENTHESES}
    assert with_format == columns | {"19", "25.net_change", "27.net_change"}
    plain = {pf.line for pf in pack.fields if pf.type == "money"} - with_format
    assert {"16", "17", "18", "20", "21", "22", "23", "25.original", "25", "27.original", "27"} <= plain


def test_a_drop_in_dependents_prints_in_parentheses_and_reads_back(tmp_path: Path):
    """TX1040X-5: Part I line 25 / 27 column B on the 2025 pack's own field names, filled and read back."""
    pack = load_pack(REPO_ROOT / "formpacks/federal/2025/f1040x/pack.yaml")
    part_i = [pf for pf in pack.fields if pf.line.split(".")[0] in ("25", "27")]
    blank = make_acroform_pdf(tmp_path / "blank.pdf", [{"name": f"{pack.acroform_root}.{pf.field}", "page": 2}
                                                       for pf in part_i])
    values = {"25.original": 2, "25.net_change": -1, "25": 1, "27.original": 1, "27.net_change": -1, "27": 0}
    out = tmp_path / "filled.pdf"
    fill_form(pack, values, blank, out)
    disk = _on_disk(out)
    by_line = {pf.line: f"{pack.acroform_root}.{pf.field}" for pf in part_i}
    assert (disk[by_line["25.net_change"]], disk[by_line["27.net_change"]]) == ("(1)", "(1)")
    assert disk[by_line["25"]] == "1" and disk[by_line["25.original"]] == "2"
    report = verify_form(pack, disk, expected=values)
    assert all(a.status == "PASS" for a in report.assertions if a.line in values), report.assertions
    by_relation = {c.relation: c.status for c in report.relations}
    assert by_relation["25 == 25.original + 25.net_change"] == "PASS"
    assert by_relation["27 == 27.original + 27.net_change"] == "PASS"
    minus = {**disk, by_line["25.net_change"]: "-1"}      # the old rendering: the same number, the wrong form
    assert any(a.status == "FAIL" for a in verify_form(pack, minus, expected=values).assertions
               if a.line == "25.net_change")


def test_no_other_pack_opts_in():
    users = sorted({str(p.relative_to(REPO_ROOT / "formpacks").parent) for p in (REPO_ROOT / "formpacks").glob(
        "**/pack.yaml") if MONEY_PARENTHESES in p.read_text(encoding="utf-8")})
    assert users == ["federal/2023/f1040x", "federal/2024/f1040x", "federal/2025/f1040x"]
