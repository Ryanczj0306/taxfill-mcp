"""Virginia Form 760, TY2026 (Phase K JS7a, 2026-12-22): the port and the state's TY2026 knowledge pack.

The 2026 blank merges the page-1 and page-2 SSN fields ("SSN 1", "SSN 2") into ONE field "SSN" with a widget on each
page, so the pack carries no page-2 mirror. Everything else kept its name and place. The people and amounts here are
made up; the figures under test are the ones the 2026 form and instructions print.
"""
from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest
import yaml

from taxfill_core.calc import state_tax
from taxfill_core.knowledge import load_state_knowledge
from taxfill_core.schemas.formpack import load_pack
from taxfill_core.verify import relations, verify_form

REPO = Path(__file__).resolve().parents[3]
KNOWLEDGE = REPO / "knowledge"
PACK_ID = "states/va/2026/va760"
# A made-up joint return: one spouse is 66, so the $12,000 age deduction falls by the income above $75,000
# ($89,000 less $7,000 of Social Security is $82,000: $12,000 - $7,000 = $5,000); $55,000 is taxed at $2,905.
RETURN = {
    "1": 89000, "2": 600, "3": 89600, "line4_you_age_deduction": 5000, "4": 5000, "5": 7000, "6": 400, "7": 100,
    "8": 12500, "9": 77100, "11": 17500, "12": 2660, "13": 1940, "14": 22100, "15": 55000,
    "16": 2905, "17.spouse_vagi": 31000, "17": 259, "18": 2646,
    "19a": 2100, "19b": 900, "20": 300, "21": 40, "22": 60, "24": 75, "25": 25, "26": 3500,
    "28": 854, "29": 200, "30": 50, "31": 25, "33": 9, "34": 284, "36": 570,
}
IDENTITY = {
    "your_first_name": "Dana", "your_middle_initial": "Q", "your_last_name": "Sample", "your_ssn": "999-88-0101",
    "your_first_four_letters_last_name": "SAMP", "spouse_first_name": "Robin", "spouse_last_name": "Sample",
    "spouse_ssn": "999-88-0102", "spouse_first_four_letters_last_name": "SAMP", "address": "12 Example Lane",
    "city_town_or_post_office": "Richmond", "state": "VA", "zip_code": "23220", "your_birthdate": "03041960",
    "spouse_birthdate": "07081970", "locality_code": "760", "filing_status_code": "2",
    "exemptions_section_a_spouse_if_filing_status_2": "1", "exemptions_section_a_total_count": "2",
    "exemptions_section_a_dollar_amount": 1860, "exemptions_section_b_you_over_65": "1",
    "exemptions_section_b_total_count": "1", "exemptions_section_b_dollar_amount": 800,
    "line33_no_sales_use_tax_due::on": False, "account_type::savings": True,
    "bank_routing_transit_number": "250250025", "bank_account_number": "2020208612",
}


def _pack(year: int = 2026):
    return load_pack(REPO / "formpacks" / "states" / "va" / str(year) / "va760" / "pack.yaml")


def _gate():
    """scripts/label_adjacency.py, loaded once per process under the name test_label_adjacency.py uses."""
    if "label_adjacency" not in sys.modules:
        spec = importlib.util.spec_from_file_location("label_adjacency", REPO / "scripts" / "label_adjacency.py")
        sys.modules["label_adjacency"] = module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return sys.modules["label_adjacency"]


# ── the map, offline ────────────────────────────────────────────────────────


def test_the_ssn_is_one_field_with_no_mirror():
    pack = _pack()
    assert [f.line for f in pack.fields if f.field == "SSN"] == ["your_ssn"]
    assert not {"SSN 1", "SSN 2"} & {f.field for f in pack.fields}
    assert not pack.mirrors and "page2_your_ssn" not in {f.line for f in pack.fields}


def test_every_other_binding_is_the_2025_one():
    """The 2026 blank kept every other name and /Rect (the network census below), so the maps differ on the SSN only."""
    then, now = ({f.line: (f.field, f.type, f.maxlen, f.on_state, f.comb, f.format) for f in _pack(y).fields}
                 for y in (2025, 2026))
    assert set(then) - set(now) == {"page2_your_ssn"} and not set(now) - set(then)
    assert {k for k in now if now[k] != then[k]} == {"your_ssn"}


def test_the_amended_oval_and_reason_code_are_mapped():
    field_of = {f.line: f.field for f in _pack().fields}
    assert field_of["amended_return::on"] == "Amended Return"
    assert field_of["amended_return_reason_code"] == "Reason Code"


def test_a_made_up_return_satisfies_every_relation_and_each_total_is_guarded():
    pack = _pack()
    good = relations(pack, RETURN)
    assert len(good) == 8 and {c.status for c in good} == {"PASS"}
    for total in ("3", "8", "9", "14", "15", "18", "26", "34"):
        assert "FAIL" in {c.status for c in relations(pack, {**RETURN, total: RETURN[total] + 7})}, total


# ── the knowledge pack ──────────────────────────────────────────────────────


@pytest.mark.parametrize("base, status, exemptions, dependents, after, tax", [
    (99680, "single", 1, 0, 90000, 4918),               # the booklet's own example: $4,917.50, "rounded to $4,918"
    (99680, "head_of_household", 1, 0, 90000, 4918),    # no Virginia status of its own: the Single amounts
    (99680, "married_filing_separately", 1, 0, 90000, 4918),
    (70220, "married_filing_jointly", 2, 2, 49000, 2560),
    (12680, "single", 1, 0, 3000, 60),                  # each bracket's printed constant
    (14680, "single", 1, 0, 5000, 120),
    (26680, "single", 1, 0, 17000, 720),
])
def test_state_tax_reproduces_the_2026_rate_schedule(base, status, exemptions, dependents, after, tax):
    got = state_tax("va", base, 2026, exemptions, dependents, status, knowledge_dir=KNOWLEDGE)
    assert (got.base_after_exemptions, got.tax) == (after, tax)


def test_the_2026_figures_are_the_printed_ones():
    kb = load_state_knowledge("va", 2026, base_dir=KNOWLEDGE)
    assert {k: v.amount for k, v in kb.tax.exemptions.items()} == {
        "personal": 930, "dependent": 930, "age_65": 800, "blind": 800}
    assert kb.tax.standard_deduction == {
        "single": 8750, "married_filing_jointly": 17500, "married_filing_separately": 8750, "head_of_household": 8750}
    assert any("$11,950" in n and "$23,900" in n for n in kb.tax.notes)
    due = kb.schema_v2.logistics.deadlines
    assert due.filing_due_date == "2027-05-01" and "Saturday" in due.verification


def test_every_source_is_a_2026_virginia_document():
    """No 2025 figure is carried forward: every cited document is TY2026's own (the payments page has no year)."""
    pack = load_state_knowledge("va", 2026, base_dir=KNOWLEDGE).schema_v2
    for row in pack.sources:
        assert row.url.startswith("https://www.tax.virginia.gov/") and "2026" in row.url, row.url
        assert all(d.startswith("2026 ") for d in row.descriptions), row.id


def test_what_is_not_carried_is_declared():
    pack = load_state_knowledge("va", 2026, base_dir=KNOWLEDGE).schema_v2
    text = " ".join(g.detail for g in pack.gaps)
    for absent in ("2026 tax table", "poverty guideline table", "Schedule CR credits", "Tax Bulletin 26-1", "Form 760PY"):
        assert absent in text, absent


# ── the 2026 blank ──────────────────────────────────────────────────────────


def _widgets(blank: Path) -> list[tuple[str, int, list[float]]]:
    import pypdf

    out = []
    for number, page in enumerate(pypdf.PdfReader(str(blank)).pages, 1):
        for annot in page.get("/Annots") or []:
            annot = annot.get_object()
            if annot.get("/Subtype") != "/Widget":
                continue
            name = annot.get("/T") or annot["/Parent"].get_object()["/T"]
            out.append((str(name), number, [float(v) for v in annot["/Rect"]]))
    return out


def test_the_cautions_of_the_2025_pack_are_kept_or_declared():
    """The first draft of this pack dropped them without saying so."""
    raw = yaml.safe_load((REPO / "knowledge" / "states" / "va" / "2026.yaml").read_text(encoding="utf-8"))
    # a federal qualifying surviving spouse gets the joint deduction, which the booklet does not say
    joint = state_tax("va", 64000, 2026, exemptions_count=1, dependents_count=1,
                      filing_status="qualifying_surviving_spouse")
    single = state_tax("va", 64000, 2026, exemptions_count=1, dependents_count=1, filing_status="single")
    assert joint.tax < single.tax and "which Virginia filing status a federal qualifying surviving spouse" in joint.work
    assert any("qualifying surviving spouse" in gap["detail"] for gap in raw["gaps"])
    # the low-income and earned income credits: one of the two, and the disqualifiers (booklet page 26)
    credits = {c["name"]: c["eligibility"]["quote"] for c in raw["credits"]["items"]}
    for name in ("Credit for Low-Income Individuals", "Refundable Virginia Earned Income Credit"):
        assert "You can only claim one of these credits." in credits[name] and "may NOT be claimed if" in credits[name]
    assert "Age deduction" in joint.work and "claimed as a dependent" in joint.work
    assert "Arizona, California, or Oregon" in credits["Credit for Tax Paid to Another State"]
    # the section 179 limit whole, and the extension and late penalties (page 27)
    quotes = " ".join(q["quote"] for c in raw["law_changes"]["changes"] for q in c["quotes"])
    assert "$1,280,000 has been claimed, which limitation must be reduced" in quotes and "$3,200,000" in quotes
    extension = raw["logistics"]["deadlines"]["automatic_extension"]
    assert "2% per month" in extension and "6% per month" in extension and "late filing penalty of 30%" in extension


@pytest.mark.network
def test_the_blank_is_the_2026_form_and_only_the_ssn_field_changed():
    import pypdfium2 as pdfium

    from taxfill_core.fetch import fetch_pack_blank

    blank = fetch_pack_blank(_pack())
    faces = [page.get_textpage().get_text_bounded() for page in pdfium.PdfDocument(str(blank))]
    assert "2026 Virginia Form 760" in faces[0] and "File by May 1, 2027" in faces[0] and "2026 Form 760" in faces[1]
    assert "X $930" in faces[0] and "X $800" in faces[0] and "$11,950" in faces[0] and "$23,900" in faces[0]
    now, then = _widgets(blank), _widgets(fetch_pack_blank(_pack(2025)))
    assert (len(now), len({n for n, *_ in now})) == (115, 113) and len(then) == 115
    assert [(p, round(r[0]), round(r[1])) for n, p, r in now if n == "SSN"] == [(1, 362, 684), (2, 418, 735)]
    was = {"SSN 1": "SSN", "SSN 2": "SSN"}
    key = lambda w: (w[0], w[1], w[2][0])  # noqa: E731
    for a, b in zip(sorted(((was.get(n, n), p, r) for n, p, r in then), key=key), sorted(now, key=key), strict=True):
        assert a[:2] == b[:2] and max(abs(x - y) for x, y in zip(a[2], b[2], strict=True)) < 0.2, (a, b)


@pytest.mark.network
def test_the_filled_return_verifies_and_one_ssn_write_fills_both_pages(tmp_path):
    import pypdfium2 as pdfium

    from taxfill_core.fetch import fetch_pack_blank
    from taxfill_core.filler import fill_form

    pack = _pack()
    values, out = {**IDENTITY, **RETURN}, tmp_path / "va760.pdf"
    fill_form(pack, values, fetch_pack_blank(pack), out, rehearsal=True)
    report = verify_form(pack, out, expected=values, rehearsal=True)
    assert report.ok, report
    document = pdfium.PdfDocument(str(out))
    document.init_forms()
    for number, rect in ((0, (361.7, 683.8, 492.9, 700.5)), (1, (418.0, 735.3, 549.5, 752.1))):
        page = document[number]
        page.flatten()
        left, bottom, right, top = rect
        text = document[number].get_textpage().get_text_bounded(left=left, bottom=bottom, right=right, top=top)
        assert re.sub(r"\D", "", text) == "999880101", f"page {number + 1}: {text!r}"


@pytest.mark.network
@pytest.mark.parametrize("year", [2025, 2026])
def test_every_numbered_key_sits_beside_its_printed_line(year):
    """P-031 / P-032 on the base pack and the port: the gate's own reading."""
    from taxfill_core.fetch import fetch_pack_blank

    gate = _gate()
    pack_id = f"states/va/{year}/va760"
    result = gate.check_pack(pack_id, fetch_pack_blank(_pack(year)))
    assert result.disagreements == []
    numbered = {f.line for f in _pack(year).fields if re.fullmatch(r"\d+[ab]?", f.line)}
    assert numbered == {str(n) for n in range(1, 37) if n != 19} | {"19a", "19b"}
    # 2025's face gives the anchor no reading beside the line 4 total; 2026's does.
    assert numbered - result.checked_keys == ({"4"} if year == 2025 else set())
    assert {"17.spouse_vagi", "line1_loss::yes", "line32_760c_760f_enclosed::on"} <= result.checked_keys
