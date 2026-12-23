"""P-047 (2026-12-23): a printed count is checked against what it counts, as the PDF holds both.

Delaware PIT-RES 2023 line 26b prints two boxes, "Spouse 60 or over" and "Self 60 or over", then "Enter number of boxes
checked on Line 26b", and the blank ships that count holding "0". A fill that ticked a box and left the count out said
0 boxes beside a ticked one: fill_form writes what it is given, and verify_form passed, because relation math read money
lines only and the pack could not state the rule. The same gap failed CORRECT returns on Oklahoma Form 511 2024, whose
two relations multiply a typed count ("11 == 11.count * 1000"): the count on the PDF was read as a blank.

A relation now reads every operand from the PDF: a ticked box is 1, an unticked one 0, a text line its number.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from pdf_fixtures import make_acroform_pdf

from taxfill_core.fetch import OfflineFetchError, fetch_pack_blank
from taxfill_core.filler import fill_form
from taxfill_core.schemas.formpack import FormPack, load_pack
from taxfill_core.verify import FilingItem, relations, verify_filing, verify_form

STATES = Path(__file__).resolve().parents[3] / "formpacks" / "states"
COUNT = "5.count == 5.spouse + 5.self"
CREDIT = "5 == 5.count * 110.0"
PACK = FormPack.model_validate({
    "form": "COUNTED-1", "jurisdiction": "federal", "tax_year": 2023,
    "source_url": "https://www.irs.gov/pub/irs-pdf/counted1.pdf", "pdf_sha256": "...", "acroform_root": "",
    "fields": [
        {"line": "5.spouse", "field": "spouse", "type": "checkbox", "on_state": "/Yes"},
        {"line": "5.self", "field": "self", "type": "checkbox", "on_state": "/Yes"},
        {"line": "5.count", "field": "count", "type": "text", "maxlen": 4},
        {"line": "5", "field": "credit", "type": "money"},
    ],
    "relations": [COUNT, CREDIT],
})


@pytest.fixture
def counted_blank(tmp_path: Path) -> Path:
    """Two boxes, their count (shipped holding "0", as Delaware ships it) and "x $110"."""
    return make_acroform_pdf(tmp_path / "blank.pdf", [
        {"name": "spouse", "kind": "checkbox", "on_value": "/Yes"},
        {"name": "self", "kind": "checkbox", "on_value": "/Yes"},
        {"name": "count", "maxlen": 4, "value": "0"}, {"name": "credit"}])


def _check(report, relation: str):
    (found,) = [c for c in report.relations if c.relation == relation]
    return found


@pytest.mark.parametrize(("values", "status", "sides"), [
    ({"5.self": True}, "FAIL", (0, 1)),                                              # the blank's own 0 left standing
    ({"5.self": True, "5.count": ""}, "FAIL", (0, 1)),                               # the count left empty
    ({"5.self": True, "5.count": "2", "5": 220}, "FAIL", (2, 1)),                    # one box, counted as two
    ({"5.count": "1", "5": 110}, "FAIL", (1, 0)),                                    # a count and no box
    ({"5.self": True, "5.count": "1", "5": 110}, "PASS", (1, 1)),
    ({"5.self": True, "5.spouse": True, "5.count": 2, "5": 220}, "PASS", (2, 2)),
    ({"5.self": False, "5.spouse": False}, "PASS", (0, 0)),                          # nobody 60 or over
])
def test_p047_the_count_must_be_the_number_of_ticked_boxes(counted_blank, tmp_path, values, status, sides):
    out = tmp_path / "filled.pdf"
    fill_form(PACK, values, counted_blank, out)
    report = verify_form(PACK, out, expected=values)
    check = _check(report, COUNT)
    assert (check.status, (check.lhs, check.rhs)) == (status, sides), check.detail
    assert report.ok is (status == "PASS"), [c.detail for c in report.relations]
    # verify_filing reads the same relation off the same PDF
    filing = verify_filing([FilingItem(form_key="counted", pack=PACK, pdf_path=out)])
    assert _check(filing, f"counted: {COUNT}").status == status and filing.ok is report.ok


def test_p047_the_failure_names_the_boxes_and_the_number_to_write(counted_blank, tmp_path):
    fill_form(PACK, {"5.self": True}, counted_blank, tmp_path / "filled.pdf")
    detail = _check(verify_form(PACK, tmp_path / "filled.pdf"), COUNT).detail
    assert "read from the PDF (a ticked box is 1): 5.spouse = 0, 5.self = 1, 5.count = 0" in detail
    assert "it must equal the right side, 1" in detail


def test_p047_a_typed_count_is_a_number_in_a_printed_product(counted_blank, tmp_path):
    """Oklahoma's shape, a typed count times a printed factor: a right one passes, a wrong one fails, a word fails."""
    out = tmp_path / "filled.pdf"
    for count, credit, status in (("1", 110, "PASS"), ("1", 220, "FAIL"), ("one", 110, "FAIL")):
        fill_form(PACK, {"5.self": True, "5.count": count, "5": credit}, counted_blank, out)
        check = _check(verify_form(PACK, out), CREDIT)
        assert check.status == status, (count, credit, check.detail)
    assert "line '5.count' carries a non-numeric or non-finite value 'one'" in check.detail


def test_p047_the_pdf_decides_not_the_number_the_caller_hands_in():
    ticked = {"spouse": "/Off", "self": "/Yes", "count": "0"}
    (count, _) = relations(PACK, {"5.count": 1}, fields=ticked)
    assert (count.status, count.lhs, count.rhs) == ("FAIL", 0, 1)
    # with no dump there is nothing to read: the caller's numbers are the only ones there are
    (count, credit) = relations(PACK, {"5.count": 2, "5.spouse": 1, "5.self": 1, "5": 220})
    assert (count.status, credit.status) == ("PASS", "PASS")


def test_p047_one_radio_field_counts_its_chosen_option_only():
    """Options that share one field all read the same value on disk; only the chosen one is ticked."""
    pack = FormPack.model_validate({
        **PACK.model_dump(), "relations": ["5.count == 5.spouse + 5.self"],
        "fields": [{"line": "5.spouse", "field": "who", "type": "checkbox", "on_state": "/1", "group": "who"},
                   {"line": "5.self", "field": "who", "type": "checkbox", "on_state": "/2", "group": "who"},
                   {"line": "5.count", "field": "count", "type": "text"}]})
    (check,) = relations(pack, {}, fields={"who": "/2", "count": "1"})
    assert (check.status, check.lhs, check.rhs) == ("PASS", 1, 1)


# The packs: Delaware's four forms that print the count, and Oklahoma Form 511 2024's two products of a typed count.
DE_COUNTS = {("2023", "pit_res"): "26b", ("2024", "pit_res"): "27b", ("2025", "pit_res"): "27b",
             ("2023", "pit_non"): "43b"}


def _de(year: str, form: str) -> tuple[FormPack, str, str]:
    line = DE_COUNTS[year, form]
    return (load_pack(STATES / "de" / year / form / "pack.yaml"), line,
            f"{line}.boxes_checked == {line}.spouse_over_60 + {line}.self_over_60")


def _blank(pack: FormPack) -> Path:
    try:
        return Path(fetch_pack_blank(pack))
    except OfflineFetchError as exc:  # pragma: no cover - offline with a cold cache
        pytest.skip(f"cache empty and network unreachable: {exc}")


@pytest.mark.parametrize(("year", "form"), DE_COUNTS)
def test_p047_every_delaware_form_states_its_count(year, form):
    pack, _, relation = _de(year, form)
    assert relation in pack.relations


@pytest.mark.network
@pytest.mark.parametrize(("year", "form"), DE_COUNTS)
def test_p047_a_delaware_count_left_out_beside_a_ticked_box_fails(year, form, tmp_path):
    """On the real blanks: PIT-RES 2023 and 2024 ship the count holding "0", the other two ship it empty."""
    pack, line, relation = _de(year, form)
    blank, out = _blank(pack), tmp_path / "de.pdf"
    ticked = {f"{line}.self_over_60": True}
    for values, status in ((ticked, "FAIL"), ({**ticked, f"{line}.boxes_checked": "1"}, "PASS"),
                           ({**ticked, f"{line}.spouse_over_60": True, f"{line}.boxes_checked": "2"}, "PASS"),
                           ({f"{line}.self_over_60": False}, "PASS")):
        fill_form(pack, values, blank, out)
        check = _check(verify_form(pack, out, expected=values), relation)
        assert check.status == status, (values, check.detail)


@pytest.mark.network
def test_p047_a_correct_oklahoma_511_2024_count_passes(tmp_path):
    pack = load_pack(STATES / "ok" / "2024" / "form511" / "pack.yaml")
    products = ("11 == 11.count * 1000", "f538s.15 == f538s.15.count * 40.0")
    right = {"11.count": "2", "11": 2000, "f538s.15.count": "2", "f538s.15": 80}
    for values, status in ((right, "PASS"), ({**right, "11.count": "3", "f538s.15.count": "1"}, "FAIL")):
        fill_form(pack, values, _blank(pack), tmp_path / "ok.pdf")
        report = verify_form(pack, tmp_path / "ok.pdf", expected=values)
        assert [_check(report, relation).status for relation in products] == [status, status]
