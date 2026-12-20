"""JX1 (P-042): what verify catches on a Form 1040-X, R1-R9 of the JX1 audit.

Before JX1 verify checked only the 1040-X's column C arithmetic: C = A + B on a line (R1), column A's own lines (R2),
21 = 22 + 23 (R3), the provenance of lines 18 and 16 (R4, R5), column C against the attached corrected return (R6),
the manifest's line 23 (R7), a 1040-X marked not amended (R8, test_amended_returns.py) and the header year (R9) all
passed. The rules: Instructions for Form 1040-X (Rev. December 2025), Columns A Through C (p. 7), Lines 18-23 (p. 10),
Resident and nonresident aliens (p. 2); the face: "You must: Attach a completed Form 1040, 1040-SR, or 1040-NR, with
your changes, for the return year entered below". Every name and amount is fictitious.
"""

from __future__ import annotations

import re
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
    # the header year, column A line 5 (TX1040X-4) and 14 column C ties (lines 1-15 but 3 and 9)
    checks = _x_checks(good)
    assert _fails(good) == [] and len(checks) == 16, [(c.relation, c.status, c.detail) for c in checks]
    assert all(c.status == "PASS" for c in checks), [(c.relation, c.status) for c in checks]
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


def test_a_literally_blank_page_1_beside_a_1040nr_is_not_failed():
    """TX1040X-2. The 1040-X filled exactly as the paper procedure says: name, SSN and the Part II explanation only.
    Instructions for Form 1040-X (Rev. December 2025), p. 2: "Enter your name, current address, and social security
    number (SSN) or individual taxpayer identification number (ITIN) on the front of Form 1040-X. Don't enter any other
    information on page 1." The blank header year is SKIPPED with that caution; a year entered wrong still FAILs."""
    nr_pack = _pack(2025, "f1040nr")
    nr = FilingItem(form_key="f1040nr", pack=nr_pack, fields=_dump(nr_pack, {"11a": 61_000, "24": 8_220}))
    page_1_blank = _x_item({"explanation": "Example: a Form 1099-INT from Example Bank arrived after filing."})
    assert set(page_1_blank.fields) == {qualified_field_name(page_1_blank.pack, f) for f in page_1_blank.pack.fields
                                        if f.line in {*IDENTITY, "explanation"}}
    report = verify_filing([page_1_blank, nr])
    assert _fails(report) == []
    (year,) = [c for c in _x_checks(report) if c.relation == "f1040x.amended_year == 2025"]
    assert year.status == "SKIPPED" and "Don't enter any other information on page 1" in year.detail
    paper = next(c for c in _x_checks(report) if c.relation.endswith("(paper)"))
    assert paper.status == "PASS"
    wrong = verify_filing([_x_item({"amended_year": "2019"}), nr])
    assert _fails(wrong) == ["f1040x.amended_year == 2025"]
    # Beside a Form 1040 the blank year still FAILs (test_r9_the_header_year_is_the_packs); report.ok for such a
    # 1040-X beside a sound Form 1040-NR: test_a_1040x_filled_exactly_per_the_1040nr_paper_procedure_verifies_ok.


# An address the paper procedure enters on page 1 (and the 1040-NR carries); fictitious.
ADDRESS = {"mailing_address.street": "100 Example Way", "mailing_address.city": "Example City",
           "mailing_address.state": "TN", "mailing_address.zip": "37000"}


def test_a_1040x_filled_exactly_per_the_1040nr_paper_procedure_verifies_ok():
    """TX1040X-2 (round-2 residual). Instructions for Form 1040-X (Rev. December 2025), p. 2: "If you are filing Form
    1040-X on paper to amend Form 1040-NR, or to file the correct return, do the following. Enter your name, current
    address, and social security number (SSN) or individual taxpayer identification number (ITIN) on the front of
    Form 1040-X. Don't enter any other information on page 1. Also don't complete Part I on page 2 of Form 1040-X."
    p. 7 puts those rules before "Always complete the top of page 1 through Amended return filing status" ("Unless
    other specific instructions or rules apply to your return, such as those under Resident and nonresident aliens,
    earlier, applicable to paper filers, follow the rules below"). The f1040x packs' filing_status group is required,
    so before this fix the unanswered group FAILed the checkboxes section and report.ok stayed False; it is now
    SKIPPED with the procedure and its e-file caution ("If you are electronically filing Form 1040-X to amend Form
    1040-NR, you must complete the Form 1040-X in its entirety", p. 2), in that case only."""
    nr_pack = _pack(2025, "f1040nr")
    nr = FilingItem(form_key="f1040nr", pack=nr_pack, fields=_dump(nr_pack, {
        **IDENTITY, **ADDRESS, "filing_status.single": True, "digital_assets.no": True,
        # P-045: Pub. 519 (2025) p. 51 — "check the “Other” checkbox on top of the corrected return and write
        # “Amended” on the entry line".
        "special_processing.other": True, "special_processing.other_text": "Amended"}))
    page_1 = _x_item({**ADDRESS, "explanation": "Example: filing the correct return, Form 1040-NR attached."})
    report = verify_filing([page_1, nr])
    assert report.ok, [(c.group, c.detail) for c in report.checkboxes if c.status == "FAIL"]
    (amended,) = [c for c in report.cross_form if "marked \"Amended\"" in c.relation]
    assert amended.status == "PASS"
    unmarked = FilingItem(form_key="f1040nr", pack=nr_pack, fields=_dump(nr_pack, {
        **IDENTITY, **ADDRESS, "filing_status.single": True, "digital_assets.no": True}))
    bad = verify_filing([page_1, unmarked])
    assert not bad.ok and any(c.status == "FAIL" and "write \"Amended\" on its entry line" in c.detail
                              for c in bad.cross_form)
    (status,) = [c for c in report.checkboxes if c.group == "f1040x: filing_status"]
    assert status.status == "SKIPPED"
    assert "Don't enter any other information on page 1" in status.detail
    assert "you must complete the Form 1040-X in its entirety" in status.detail
    assert {c.group: c.status for c in report.checkboxes if c.group.startswith("f1040nr")} == {
        "f1040nr: filing_status": "PASS", "f1040nr: digital_assets": "PASS"}
    (p003,) = [c for c in report.pitfall_checks if c.id == "P-003"]
    assert p003.status == "PASS" and "2 required checkbox(es)/group(s) answered, 1 SKIPPED" in p003.detail
    # Not that case: amounts on page 1 beside the 1040-NR (not the paper procedure) keep the filing status FAIL ...
    with_amounts = verify_filing([_x_item({**ADDRESS, "1.original": 61_000, "1": 61_000}), nr])
    assert {c.group: c.status for c in with_amounts.checkboxes}["f1040x: filing_status"] == "FAIL"
    # ... and so does a 1040-X with no filing status beside a Form 1040, or beside none.
    r = _result()
    no_status = {k: v for k, v in r.lines.items() if not k.startswith("filing_status")}
    for items in ([_x_item(no_status), _f1040_item(CORRECTED), _sched3_item(SCHED_3)], [_x_item(no_status)]):
        beside = verify_filing(items)
        assert not beside.ok
        assert {c.group: c.status for c in beside.checkboxes}["f1040x: filing_status"] == "FAIL"
    # Two boxes checked FAIL beside the 1040-NR too (exactly one is allowed).
    two = verify_filing([_x_item({**ADDRESS, "filing_status.single": True, "filing_status.hoh": True}), nr])
    assert {c.group: c.status for c in two.checkboxes}["f1040x: filing_status"] == "FAIL"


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


# ── TX1040X-3: a 1040-X completed per the "which lines to complete" chart ───────────────────────────────────────────
# Instructions for Form 1040-X (Rev. December 2025), Columns A Through C, p. 7: "IF you are changing only... THEN
# complete Form 1040-X..." with the rows "other taxes lines 6-23" and "payments and refundable credits lines 11-23".

def _from_line(lines: dict, first: int) -> dict:
    """The op's lines without the three-column lines above ``first`` (the header and lines 16-23 kept)."""
    def number(key: str) -> int | None:
        m = re.match(r"\d+", key)
        return int(m.group(0)) if m else None
    return {k: v for k, v in lines.items() if number(k) is None or number(k) >= first}


# The Form W-2c: box 2 7,800 -> 8,400, nothing else changes (a further refund of 600).
W2C = {**{k: v for k, v in ORIGINAL.items() if k not in ("34", "35a")}, "25d": 8_400, "33": 8_400}
# Household employment taxes of 1,000 left off the original (Schedule 2): tax 5,555 + 1,000 = 6,555 total tax.
OTHER_TAXES = {**{k: v for k, v in ORIGINAL.items() if k not in ("34", "35a")}, "23": 1_000, "24": 6_555}


@pytest.mark.parametrize("corrected,first,owed", [(W2C, 11, -600), (OTHER_TAXES, 6, 1_000)],
                         ids=["payments_lines_11_to_23", "other_taxes_lines_6_to_23"])
def test_the_chart_lets_the_lines_above_the_change_stay_blank(corrected, first, owed):
    r = form_1040x(2025, _ret(ORIGINAL), _ret(corrected), payments={"refund_received": 2_245})
    assert -r.bottom_line == owed
    pack = _pack(2025, "f1040x")
    # The op's full output still ties line by line (no chart skip: line 1 is filled).
    full = verify_filing([_x_item(r.lines), _f1040_item(corrected)], independent={"f1040x": r.independent})
    assert _fails(full) == [] and not [c for c in _x_checks(full) if c.status == "SKIPPED"]
    assert not [c for c in full.relations if c.relation.startswith("f1040x") and c.status != "PASS"]
    # As the chart allows: lines `first`-23 only.
    lines = _from_line(r.lines, first)
    independent = {k: v for k, v in r.independent.items() if k in lines}
    single = verify_form(pack, _dump(pack, lines), independent=independent)
    assert single.ok, [(c.relation, c.detail) for c in (*single.relations, *single.cross_form) if c.status == "FAIL"]
    skipped = [c for c in single.relations if c.status == "SKIPPED"]
    assert all("lets a 1040-X that changes only" in c.detail and "p. 7" in c.detail for c in skipped)
    # Lines 11-23: the column C relation that predates JX1 and the column A one it added read the blank 8 and 10.
    # Lines 6-23: every relation holds on the blank lines 1-5 (3 == 1 - 2 is 0 == 0).
    assert {c.relation for c in skipped} == ({"11 == 8 + 10", "11.original == 8.original + 10.original"}
                                             if first == 11 else set())
    (line_5,) = [c for c in single.cross_form if "5.original" in c.relation]
    assert line_5.status == "SKIPPED" and "lets a 1040-X that changes only" in line_5.detail
    filing = verify_filing([_x_item(lines), _f1040_item(corrected)])
    assert _fails(filing) == []
    chart_skips = {c.relation.split(" ==")[0] for c in _x_checks(filing)
                   if c.status == "SKIPPED" and "lets a 1040-X that changes only" in c.detail}
    above = {"1", "2", "4a", "4b", "5", "6", "7", "8", "10"} if first == 11 else {"1", "2", "4a", "4b", "5"}
    assert chart_skips == {f"f1040x.{n}" for n in above} | {"f1040x.5.original"}
    ties = {c.relation.split(" ==")[0]: c.status for c in _x_checks(filing)}
    assert ties["f1040x.11"] == "PASS" and ties[f"f1040x.{first}"] == "PASS"
    assert not [c for c in filing.relations if c.relation.startswith("f1040x") and c.status == "FAIL"]


def test_a_partially_filled_line_above_the_change_is_still_checked():
    r = form_1040x(2025, _ret(ORIGINAL), _ret(W2C), payments={"refund_received": 2_245})
    pack = _pack(2025, "f1040x")
    # Line 8 column A only: line 8 is the first line entered, and no chart row changes it with lines 6 and 7 blank.
    partial = {**_from_line(r.lines, 11), "8.original": 5_555}
    single = verify_form(pack, _dump(pack, partial))
    assert "11 == 8 + 10" in {c.relation for c in single.relations if c.status == "FAIL"}
    assert "1040-X: lines above line 8 (i1040x p. 7 chart)" in {c.relation for c in single.cross_form
                                                                if c.status == "FAIL"}
    assert {"f1040x.1 == f1040.11a", "f1040x.5 == f1040.15", "f1040x.8 == f1040.22"} <= set(
        _fails(verify_filing([_x_item(partial), _f1040_item(W2C)])))
    # Line 5 column A only, under the chart's "tax before credits lines 5-23": line 5 itself is checked.
    line_5 = {**_from_line(r.lines, 6), "5.original": 48_250}
    assert {"f1040x.5 == f1040.15", "f1040x: lines above line 5 (i1040x p. 7 chart)"} <= set(
        _fails(verify_filing([_x_item(line_5), _f1040_item(W2C)])))


# The chart row's first line may be $0, so blank (calc op form_1040x leaves a line blank when all three columns are
# $0): the lines above the row still read as the chart allows, and the lines from the row's first line to the first
# line filled read as $0 and are checked. Amounts are illustrative; the 2025 EIC of 312 (no qualifying children,
# earned income and AGI 15,000, single) and the tax of 5,075 on 44,250 are calc ops eitc and tax.
EIC_ORIGINAL = {"11a": 15_000, "12e": 15_750, "15": 0, "16": 0, "18": 0, "22": 0, "24": 0, "25d": 300, "33": 300,
                "34": 300, "35a": 300}
EIC_ADDED = {**{k: v for k, v in EIC_ORIGINAL.items() if k not in ("34", "35a")}, "27a": 312, "32": 312, "33": 612,
             "34": 612, "35a": 612}
SCHEDULE_1A_ADDED = {**{k: v for k, v in ORIGINAL.items() if k not in ("34", "35a")}, "13b": 4_000, "14": 19_750,
                     "15": 44_250, "16": 5_075, "18": 5_075, "22": 5_075, "24": 5_075, "34": 2_725, "35a": 2_725}
# Form 8962 left off the original: the excess advance premium tax credit repayment (2025 Schedule 2 line 1a, "Excess
# advance premium tax credit repayment. Attach Form 8962") reaches Form 1040 line 17 ("Amount from Schedule 2, line
# 3") and line 18, the tax before credits, with taxable income $0 on both returns.
APTC_REPAID = {**{k: v for k, v in EIC_ORIGINAL.items() if k not in ("34", "35a")}, "17": 500, "18": 500, "22": 500,
               "24": 500, "37": 200}


@pytest.mark.parametrize("original,corrected,refund,first,start,above", [
    (EIC_ORIGINAL, EIC_ADDED, 300, 11, "11", ("1", "2", "3", "4a", "4b", "5", "6", "7", "8", "10")),
    (ORIGINAL, SCHEDULE_1A_ADDED, 2_245, 4, "4a", ("1", "2", "3")),
    (EIC_ORIGINAL, APTC_REPAID, 300, 5, "5", ("1", "2", "3", "4a", "4b")),
], ids=["eic_total_tax_0_lines_11_to_23", "schedule_1a_no_qbi_lines_4a_to_23", "aptc_taxable_income_0_lines_5_to_23"])
def test_the_chart_row_may_start_on_a_zero_line_left_blank(original, corrected, refund, first, start, above):
    """TX1040X-3 (residual). Instructions for Form 1040-X (Rev. December 2025), Columns A Through C, p. 7: "IF you are
    changing only... THEN complete Form 1040-X..." with "payments and refundable credits lines 11-23", "deductions for
    tips, overtime, car loan interest, or seniors from Schedule 1-A (Form 1040) lines 4a-23" and "tax before credits
    lines 5-23". Here the row's first line (11 total tax, 4a QBI deduction, 5 taxable income) is $0 and blank, so the
    first line filled is below it; before this fix such a 1040-X FAILed lines 1 and 2 against the corrected return,
    and the Schedule 1-A one FAILed the column A line 5 check against a blank line 3."""
    r = form_1040x(2025, _ret(original), _ret(corrected), payments={"refund_received": refund})
    lines = _from_line(r.lines, first)
    starts_blank = [k for k in r.lines if k.split(".")[0] == start]
    assert starts_blank == []                                   # the op leaves the row's $0 first line blank
    pack = _pack(2025, "f1040x")
    single = verify_form(pack, _dump(pack, lines), independent={k: v for k, v in r.independent.items() if k in lines})
    assert single.ok, [(c.relation, c.detail) for c in (*single.relations, *single.cross_form) if c.status == "FAIL"]
    filing = verify_filing([_x_item(lines), _f1040_item(corrected)])
    assert _fails(filing) == [], [(c.relation, c.detail) for c in _x_checks(filing) if c.status == "FAIL"]
    assert not [c for c in filing.relations if c.relation.startswith("f1040x") and c.status == "FAIL"]
    chart_skips = {c.relation.split(" ==")[0] for c in _x_checks(filing)
                   if c.status == "SKIPPED" and "lets a 1040-X that changes only" in c.detail}
    assert chart_skips == {f"f1040x.{n}" for n in above if n != "3"} | {"f1040x.5.original"}
    (line_5,) = [c for c in _x_checks(filing) if "5.original ==" in c.relation]
    assert line_5.status == "SKIPPED" and f"the lines above line {start} blank" in line_5.detail
    assert "read as $0" in line_5.detail
    # The row's own first line reads as $0 and is tied to the corrected return (PASS: it is $0 there too).
    assert {c.relation.split(" ==")[0]: c.status for c in _x_checks(filing)}[f"f1040x.{start}"] == "PASS"


@pytest.mark.parametrize("first", [11, 5])
def test_the_chart_does_not_hide_a_change_that_reaches_above_its_row(first):
    """TX1040X-3 (round-2 regression). The chart rows starting at 5, 6 and 11 leave that line itself as filed: "tax
    before credits lines 5-23" changes line 6, "nonrefundable credits" / "other taxes lines 6-23" lines 7 and 10, and
    "payments and refundable credits lines 11-23" lines 12-15 (Instructions for Form 1040-X (Rev. December 2025),
    Columns A Through C, p. 7). The missed Form 1099-INT changes income, which the chart puts on "lines 1-23"; kept
    from line 11 (or 5) down only, line 11 (or 5) shows a net change with the lines above blank. Before this fix the
    lines 11-23 one passed verify_form and verify_filing with every tie above SKIPPED."""
    r = _result()
    lines = _from_line(r.lines, first)
    pack = _pack(2025, "f1040x")
    single = verify_form(pack, _dump(pack, lines), independent={k: v for k, v in r.independent.items() if k in lines})
    assert not single.ok
    (check,) = [c for c in single.cross_form if c.relation == f"1040-X: lines above line {first} (i1040x p. 7 chart)"]
    assert check.status == "FAIL" and "the change reaches above the chart row" in check.detail
    assert ("leaves line 11 as filed" if first == 11 else "leaves line 5 as filed") in check.detail
    assert not [c for c in single.relations if c.status == "SKIPPED"]       # nothing is read as chart-blank
    filing = verify_filing([_x_item(lines), _f1040_item(CORRECTED), _sched3_item(SCHED_3)])
    assert not filing.ok
    assert {f"f1040x: lines above line {first} (i1040x p. 7 chart)", "f1040x.1 == f1040.11a"} <= set(_fails(filing))
    assert not [c for c in _x_checks(filing) if c.status == "SKIPPED"]
    # Kept from line 6: the chart's "tax before credits lines 5-23" with line 5 $0 (taxable income $0, as in the
    # Form 8962 case above) is what the blank lines say, so verify_form cannot tell; verify_filing ties line 5.
    from_6 = _from_line(r.lines, 6)
    assert "f1040x.5 == f1040.15" in _fails(verify_filing([_x_item(from_6), _f1040_item(CORRECTED),
                                                           _sched3_item(SCHED_3)]))


# A missed W-2 of 10,000 in tips with the Schedule 1-A tips deduction of 4,000 (no QBI): AGI 64,000 -> 74,000, taxable
# income 48,250 -> 54,250, tax 5,555 -> 6,855 (calc op tax). Withholding 9,000 on both returns.
TIPS_ORIGINAL = {**{k: v for k, v in ORIGINAL.items() if k not in ("25d", "33", "34", "35a")}, "25d": 9_000,
                 "33": 9_000, "34": 3_445, "35a": 3_445}
TIPS_ADDED = {"11a": 74_000, "12e": 15_750, "13b": 4_000, "14": 4_000, "15": 54_250, "16": 6_855, "18": 6_855,
              "22": 6_855, "24": 6_855, "25d": 9_000, "33": 9_000, "34": 2_145, "35a": 2_145}


def test_the_chart_row_at_4a_does_not_hide_an_income_change():
    """TX1040X-3 (round-3 regression). The chart row "deductions for tips, overtime, car loan interest, or seniors from
    Schedule 1-A (Form 1040) lines 4a-23" (Instructions for Form 1040-X (Rev. December 2025), Columns A Through C,
    p. 7) leaves lines 1-3 as filed, so line 5 ("Subtract the total of lines 4a and 4b from line 3", the face) may
    change only by lines 4a and 4b. An income change kept as lines 4b-23 moves line 5 by 6,000 while line 4b explains
    -4,000: before this fix verify_form and verify_filing passed it with lines 1 and 2 SKIPPED."""
    r = form_1040x(2025, _ret(TIPS_ORIGINAL), _ret(TIPS_ADDED), payments={"refund_received": 3_445})
    assert (r.lines["5.original"], r.lines["5.net_change"], r.lines["4b.net_change"]) == (48_250, 6_000, 4_000)
    lines = _from_line(r.lines, 4)
    pack = _pack(2025, "f1040x")
    single = verify_form(pack, _dump(pack, lines), independent={k: v for k, v in r.independent.items() if k in lines})
    assert not single.ok
    (check,) = [c for c in single.cross_form if c.relation == "1040-X: lines above line 4a (i1040x p. 7 chart)"]
    assert check.status == "FAIL" and "column A 48,250 less their change of 4,000 gives column C 44,250, not 54,250" \
        in check.detail
    filing = verify_filing([_x_item(lines), _f1040_item(TIPS_ADDED)])
    assert {"f1040x: lines above line 4a (i1040x p. 7 chart)", "f1040x.1 == f1040.11a"} <= set(_fails(filing))
    assert not [c for c in _x_checks(filing) if c.status == "SKIPPED"]
    # The full op output still ties with no chart reading.
    full = verify_filing([_x_item(r.lines), _f1040_item(TIPS_ADDED)], independent={"f1040x": r.independent})
    assert _fails(full) == []


# ── TX1040X-4: column A line 5 ───────────────────────────────────────────────────────────────────────────────────────
# The face, line 5: "Taxable income. Subtract the total of lines 4a and 4b from line 3"; Instructions for Form 1040-X
# (Rev. December 2025), Line 5, p. 8: "If the taxable income on the return you are amending is $0 and you have made
# changes on Form 1040-X, line 1, 2, or 4b, enter on line 5, column A, the actual taxable income instead of $0."

def test_column_a_line_5_follows_lines_3_4a_and_4b():
    r = _result()
    pack = _pack(2025, "f1040x")
    relation = "1040-X.5.original == 3.original - 4a.original - 4b.original (Line 5)"
    good = verify_form(pack, _dump(pack, r.lines), independent=r.independent)
    assert good.ok and next(c for c in good.cross_form if c.relation == relation).status == "PASS"
    # A wrong column A / B that still adds up to column C: every pack relation holds.
    bad = {**r.lines, "5.original": 40_000, "5.net_change": 10_050}
    single = verify_form(pack, _dump(pack, bad))
    assert [c.relation for c in single.cross_form if c.status == "FAIL"] == [relation]
    assert not [c for c in single.relations if c.status == "FAIL"]
    filing = verify_filing([_x_item(bad), _f1040_item(CORRECTED), _sched3_item(SCHED_3)])
    assert _fails(filing) == ["f1040x.5.original == 3.original - 4a.original - 4b.original (Line 5)"]


def test_column_a_line_5_is_the_actual_taxable_income_under_the_line_5_rule():
    # The i1040x p. 8 example: a $1,000 loss shown as $0 taxable income, then $2,000 more income.
    zero_ti = {"11a": 14_750, "12e": 15_750, "15": 0, "18": 0, "24": 0, "25d": 500, "33": 500, "34": 500, "35a": 500}
    more = {"11a": 16_750, "12e": 15_750, "15": 1_000, "18": 100, "22": 100, "24": 100, "25d": 500, "33": 500}
    r = form_1040x(2025, _ret(zero_ti), _ret(more), payments={"refund_received": 500})
    assert (r.lines["5.original"], r.lines["5.net_change"], r.lines["5"]) == (-1_000, 2_000, 1_000)
    pack = _pack(2025, "f1040x")
    assert verify_form(pack, _dump(pack, r.lines), independent=r.independent).ok
    as_zero = {**r.lines, "5.original": 0, "5.net_change": 1_000}
    (check,) = [c for c in verify_form(pack, _dump(pack, as_zero)).cross_form if c.status == "FAIL"]
    assert "the actual taxable income" in check.detail and (check.lhs, check.rhs) == (0, -1_000)
    # Line 1 unchanged (a W-2c only): the rule does not apply and column A stays $0.
    w2c = form_1040x(2025, _ret(zero_ti), _ret({**{k: v for k, v in zero_ti.items() if k not in ("34", "35a")},
                                                "25d": 700, "33": 700}), payments={"refund_received": 500})
    assert "5.original" not in w2c.lines
    negative = {**w2c.lines, "5.original": -1_000, "5.net_change": 1_000}
    assert not verify_form(pack, _dump(pack, negative)).ok


# ── TX1040X-7 / REG-3: a TY2026 rehearsal ────────────────────────────────────────────────────────────────────────────

def test_a_2026_rehearsal_with_a_1040x_reports_skipped_ties_and_never_raises():
    """knowledge/federal/2026.yaml records none of the Form 1040 lines a 1040-X reads (calc op form_1040x serves
    TY2023-2025 on the Rev. December 2025 face; TY2026's 1040-X is a draft laid out differently), so the ties are
    SKIPPED. Before this fix verify_filing(rehearsal=True) raised FormLineError for f1040.other_payments."""
    x = _x_item({"amended_year": "2026", "1.original": 64_000, "1.net_change": 1_800, "1": 65_800}, year=2026)
    report = verify_filing([x, _f1040_item({"11a": 65_800}, year=2026)], rehearsal=True)
    checks = _x_checks(report)
    assert _fails(report) == []
    (tie,) = [c for c in checks if c.relation == "f1040x: column C == f1040"]
    assert tie.status == "SKIPPED" and "calc op form_1040x figures TY2023-2025" in tie.detail
    assert not [c for c in checks if "5.original" in c.relation]    # the Rev. December 2025 line 5 rule is not read

