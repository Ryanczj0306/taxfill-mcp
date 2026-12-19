"""JX1 (P-042): what verify catches on a Form 1040-X, R1-R9 of the JX1 audit.

Before JX1 verify checked only the 1040-X's column C arithmetic: C = A + B on a line (R1), column A's own lines (R2),
21 = 22 + 23 (R3), the provenance of lines 18 and 16 (R4, R5), column C against the attached corrected return (R6),
the manifest's line 23 (R7), a 1040-X marked not amended (R8, test_amended_returns.py) and the header year (R9) all
passed. The rules: Instructions for Form 1040-X (Rev. December 2025), Columns A Through C (p. 7), Lines 18-23 (p. 10),
Resident and nonresident aliens (p. 2); the face: "You must: Attach a completed Form 1040, 1040-SR, or 1040-NR, with
your changes, for the return year entered below". Every name and amount is fictitious.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from taxfill_core.filing_summary import filing_summary
from taxfill_core.file_and_pay import FilingManifestItem
from taxfill_core.form_1040x import form_1040x
from taxfill_core.schemas.formpack import MONEY_PARENTHESES, load_pack
from taxfill_core.verify import FilingItem, qualified_field_name, relations, render_money, verify_filing, verify_form

REPO_ROOT = Path(__file__).resolve().parents[3]
IDENTITY = {"name.first": "Drew", "name.last": "Example", "identifying_number": "999880107"}


def _pack(year: int, form: str):
    return load_pack(REPO_ROOT / f"formpacks/federal/{year}/{form}/pack.yaml")


def _dump(pack, values: dict) -> dict[str, str]:
    by_line = {f.line: f for f in pack.fields}
    dump: dict[str, str] = {}
    for line, value in values.items():
        if line not in by_line:
            continue
        field = by_line[line]
        name = qualified_field_name(pack, field)
        if field.type == "checkbox":
            dump[name] = (field.on_state or "/1") if value else "/Off"
        elif field.type == "money":
            dump[name] = render_money(value, parentheses=field.format == MONEY_PARENTHESES)
        else:
            dump[name] = str(value)
    return dump


# TY2025, single, TN. Original: AGI 64,000, taxable 48,250, tax 5,555, withheld 7,800, refund 2,245 (received).
ORIGINAL = {"11a": 64_000, "12e": 15_750, "15": 48_250, "18": 5_555, "22": 5_555, "24": 5_555, "25d": 7_800,
            "33": 7_800, "34": 2_245, "35a": 2_245}
# Corrected: a missed Form 1099-INT of 1,800 -> taxable 50,050, tax 5,931; Schedule 3 excess social security 300.
CORRECTED = {"11a": 65_800, "12e": 15_750, "15": 50_050, "18": 5_931, "22": 5_931, "24": 5_931, "25d": 7_800,
             "31": 300, "33": 8_100}
SCHED_3 = {"11": 300, "15": 300}


def _ret(lines: dict, schedule_3: dict | None = None, form: str = "1040") -> dict:
    out = {"form": form, "filing_status": "single", "dual_status": False, "lines": lines}
    if schedule_3:
        out["schedule_3"] = schedule_3
    return out


def _result():
    return form_1040x(2025, _ret(ORIGINAL), _ret(CORRECTED, SCHED_3), payments={"refund_received": 2_245})


def _x_item(lines: dict, key: str = "f1040x", year: int = 2025) -> FilingItem:
    pack = _pack(year, "f1040x")
    return FilingItem(form_key=key, pack=pack, fields=_dump(pack, {**IDENTITY, **lines}))


def _f1040_item(lines: dict, key: str = "f1040", year: int = 2025) -> FilingItem:
    pack = _pack(year, "f1040")
    return FilingItem(form_key=key, pack=pack, fields=_dump(pack, {**IDENTITY, "filing_status.single": True, **lines}))


def _sched3_item(lines: dict, year: int = 2025) -> FilingItem:
    pack = _pack(year, "sched_3")
    return FilingItem(form_key="sched_3", pack=pack, fields=_dump(pack, lines))


def _x_checks(report, key: str = "f1040x"):
    return [c for c in report.cross_form if c.form_key == key]


def _fails(report, key: str = "f1040x") -> list[str]:
    return [c.relation for c in _x_checks(report, key) if c.status == "FAIL"]


# ── R1-R3: the columns ───────────────────────────────────────────────────────────────────────────────────────────────

def test_r1_column_c_must_be_a_plus_b():
    pack = _pack(2025, "f1040x")
    lines = dict(_result().lines)
    assert not [c.relation for c in relations(pack, lines) if c.status == "FAIL"]
    bad = {**lines, "1.net_change": 1_000, "6.original": 5_000}
    failed = {c.relation for c in relations(pack, bad) if c.status == "FAIL"}
    assert {"1 == 1.original + 1.net_change", "6 == 6.original + 6.net_change"} <= failed


def test_r2_column_a_adds_up():
    pack = _pack(2025, "f1040x")
    bad = {**_result().lines, "3.original": 48_000}
    failed = {c.relation for c in relations(pack, bad) if c.status == "FAIL"}
    assert "3.original == 1.original - 2.original" in failed


def test_r3_line_21_is_22_plus_23():
    pack = _pack(2025, "f1040x")
    # 12C = 8,400 + 300; 17 = 8,700; 19 = 8,700 - 2,245 = 6,455; 21 = 6,455 - 5,931 = 524.
    r = form_1040x(2025, _ret(ORIGINAL), _ret({**CORRECTED, "25d": 8_400, "33": 8_700}, SCHED_3),
                   payments={"refund_received": 2_245})
    assert (r.lines["21"], r.lines["22"]) == (524, 524)
    bad = {**r.lines, "22": 524, "23": 524}
    assert "21 == 22 + 23" in {c.relation for c in relations(pack, bad) if c.status == "FAIL"}


# ── R4, R5: lines 16 and 18 have provenance through the op's `independent` ─────────────────────────────────────────

@pytest.mark.parametrize("change", [
    {"18": 4_490, "19": 3_610, "20": 2_321},          # R4: the original overpayment counted twice
    {"16": 2_245, "17": 10_345, "19": 8_100, "20": 0},  # R5: the original refund booked as a line 16 payment
])
def test_r4_r5_the_bottom_section_is_recomputed(change):
    r = _result()
    pack = _pack(2025, "f1040x")
    bad = {**r.lines, **change}
    assert verify_form(pack, _dump(pack, r.lines), independent=r.independent).ok
    report = verify_form(pack, _dump(pack, bad), independent=r.independent)
    assert not report.ok
    assert any(c.status == "FAIL" for c in report.recompute)


# ── R6: column C against the corrected return ────────────────────────────────────────────────────────────────────────

def test_r6_column_c_is_tied_to_the_corrected_return():
    r = _result()
    good = verify_filing([_x_item(r.lines), _f1040_item(CORRECTED), _sched3_item(SCHED_3)],
                         independent={"f1040x": r.independent})
    checks = _x_checks(good)  # the header year + 14 column C ties (lines 1-15 but 3 and 9)
    assert _fails(good) == [] and len(checks) == 15, [(c.relation, c.status, c.detail) for c in checks]
    assert next(c for c in checks if c.relation.startswith("f1040x.12 ==")).relation == \
        "f1040x.12 == f1040.25d + sched_3.11"
    line15 = next(c for c in checks if c.relation.startswith("f1040x.15 =="))
    assert line15.relation == ("f1040x.15 == f1040.28 + f1040.29 + f1040.30 + sched_3.9 + sched_3.12 + sched_3.14")
    assert line15.status == "PASS"
    # The same 1040-X beside a corrected return that says AGI 66,800 / tax 6,151.
    other = {**CORRECTED, "11a": 66_800, "15": 51_050, "18": 6_151, "22": 6_151, "24": 6_151, "33": 8_100}
    bad = verify_filing([_x_item(r.lines), _f1040_item(other), _sched3_item(SCHED_3)])
    assert not bad.ok
    assert set(_fails(bad)) == {"f1040x.1 == f1040.11a", "f1040x.5 == f1040.15", "f1040x.6 == f1040.18",
                                "f1040x.8 == f1040.22", "f1040x.11 == f1040.24"}


def test_r6_schedule_3_missing_skips_lines_12_and_15_with_a_caution():
    r = _result()
    report = verify_filing([_x_item(r.lines), _f1040_item(CORRECTED)])
    skipped = [c for c in _x_checks(report) if c.status == "SKIPPED"]
    assert sorted(c.relation.split(" ==")[0] for c in skipped) == ["f1040x.12", "f1040x.15"]
    assert all("no Schedule 3 is part of this filing" in c.detail for c in skipped)


def test_the_corrected_return_must_be_one_and_of_the_year():
    r = _result()
    two = verify_filing([_x_item(r.lines), _f1040_item(CORRECTED), _f1040_item(ORIGINAL, key="f1040_original")])
    assert _fails(two) == ["f1040x: one corrected return attached"]
    none = verify_filing([_x_item(r.lines)])
    (check,) = [c for c in _x_checks(none) if c.relation == "f1040x: one corrected return attached"]
    assert check.status == "SKIPPED" and "Attach a completed Form 1040, 1040-SR, or 1040-NR" in check.detail
    other_year = verify_filing([_x_item(r.lines), _f1040_item({"11": 65_800}, year=2024)])
    assert "f1040x: one corrected return attached" in _fails(other_year)


def test_an_information_only_1040x_is_skipped_not_failed():
    report = verify_filing([_x_item({"amended_year": "2025", "filing_status.single": True}), _f1040_item(CORRECTED)])
    assert _fails(report) == []
    assert any(c.status == "SKIPPED" and "You are only changing information" in c.detail for c in _x_checks(report))


# ── the Form 1040-NR paper procedure ─────────────────────────────────────────────────────────────────────────────────

def test_a_1040x_beside_a_1040nr_carries_no_amounts_on_paper():
    # F-1 OPT to H-1B on Oct 1, 2025, the fifth exempt year: a nonresident all year, Form 1040-NR.
    nr_pack = _pack(2025, "f1040nr")
    nr = FilingItem(form_key="f1040nr", pack=nr_pack, fields=_dump(nr_pack, {"11a": 61_000, "24": 8_220}))
    r = _result()
    with_amounts = verify_filing([_x_item(r.lines), nr])
    (check,) = [c for c in _x_checks(with_amounts) if c.relation.endswith("(paper)")]
    assert check.status == "FAIL" and "Don't enter any other information on page 1" in check.detail
    assert "1.original 64000" in check.detail
    header_only = verify_filing([_x_item({"amended_year": "2025"}), nr])
    assert _fails(header_only) == []


# ── R7: line 23 in the manifest ─────────────────────────────────────────────────────────────────────────────────────

def test_r7_the_manifest_carries_line_23():
    corrected = {**CORRECTED, "25d": 9_000, "33": 9_300}
    r = form_1040x(2025, _ret(ORIGINAL), _ret(corrected, SCHED_3), payments={"refund_received": 2_245},
                   apply_to_estimated_tax=500, estimated_tax_year=2026)
    # 12C = 9,300; 19 = 9,300 - 2,245 = 7,055; 21 = 7,055 - 5,931 = 1,124 = 22 624 + 23 500.
    assert (r.lines["21"], r.lines["22"], r.lines["23"]) == (1_124, 624, 500)
    item = FilingManifestItem(**r.manifest_item, state="TN")
    headline = filing_summary([item]).items[0].headline
    assert "a further refund of $624" in headline and "$500 applied to next year's estimated tax" in headline


# ── R9: the header year, and line 23's year ─────────────────────────────────────────────────────────────────────────

def test_r9_the_header_year_is_the_packs():
    r = _result()
    pack = _pack(2025, "f1040x")
    assert verify_form(pack, _dump(pack, r.lines)).ok
    wrong = verify_form(pack, _dump(pack, {**r.lines, "amended_year": "2019"}))
    assert not wrong.ok and [c.relation for c in wrong.cross_form if c.status == "FAIL"] == ["1040-X.amended_year == 2025"]
    blank = {k: v for k, v in r.lines.items() if k != "amended_year"}
    assert verify_form(pack, _dump(pack, blank)).ok      # verify_form checks a year that is entered
    filing = verify_filing([_x_item(blank), _f1040_item(CORRECTED), _sched3_item(SCHED_3)])
    assert _fails(filing) == ["f1040x.amended_year == 2025"]


def test_line_23_names_a_later_year():
    corrected = {**CORRECTED, "25d": 9_000, "33": 9_300}
    r = form_1040x(2025, _ret(ORIGINAL), _ret(corrected, SCHED_3), payments={"refund_received": 2_245},
                   apply_to_estimated_tax=500, estimated_tax_year=2026)
    pack = _pack(2025, "f1040x")
    assert verify_form(pack, _dump(pack, r.lines), independent=r.independent).ok
    for year in (None, "2025"):
        lines = {k: v for k, v in r.lines.items() if k != "23.estimated_tax_year"}
        if year:
            lines["23.estimated_tax_year"] = year
        report = verify_form(pack, _dump(pack, lines))
        assert [c.relation for c in report.cross_form if c.status == "FAIL"] == ["1040-X.23.estimated_tax_year > 2025"]
