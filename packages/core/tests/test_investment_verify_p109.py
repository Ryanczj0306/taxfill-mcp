"""P1-09b (P-041): verify_filing's investment chain — Form 8949 -> Schedule D -> Form 1040.

The faces the checks are read from (pdftotext -layout of the IRS PDFs):

* Form 8949 (2023) and (2024), Part I line 2: "Enter each total here and include on your Schedule D, line 1b (if Box A
  above is checked), line 2 (if Box B above is checked), or line 3 (if Box C above is checked)"; Part II: "line 8b
  (if Box D ...), line 9 (if Box E ...), or line 10 (if Box F above is checked)".
* Form 8949 (2025) and the 2026 draft: "line 1b (if Box A or Box G above is checked), line 2 (if Box B or Box H above
  is checked), or line 3 (if Box C or Box I above is checked)"; Part II "line 8b (if Box D or Box J ...), line 9 (if
  Box E or Box K ...), or line 10 (if Box F or Box L above is checked)".
* Schedule D (2023)-(2026), Part III: line 16 "If line 16 is a gain, enter the amount from line 16 on Form 1040 ...
  line 7" (7a from 2025); "If line 16 is zero ... enter -0-"; "21 If line 16 is a loss, enter here and on Form 1040
  ... the smaller of: The loss on line 16; or ($3,000), or if married filing separately, ($1,500)".

Every name and amount is fictitious. Schedule D and Form 8949 amounts below are worked by hand in the comments.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from taxfill_core.fetch import cached_blank_path
from taxfill_core.filler import fill_form
from taxfill_core.form_8949 import form_8949
from taxfill_core.knowledge import ProvisionalPackError, form_line_entry
from taxfill_core.schedule_d import schedule_d
from taxfill_core.schemas.formpack import load_pack
from taxfill_core.verify import FilingItem, _is_ssn_identity_line, qualified_field_name, verify_filing

REPO_ROOT = Path(__file__).resolve().parents[3]


def _pack(year: int, form: str):
    return load_pack(REPO_ROOT / f"formpacks/federal/{year}/{form}/pack.yaml")


def _line_7(year: int) -> str:
    """The Form 1040 capital gain line's pack key, from the form_lines registry (7 to 2024, 7a from 2025)."""
    return form_line_entry(year, "f1040.capital_gain").line


def _dump(pack, values: dict) -> dict[str, str]:
    """An on-disk field dump: money and text as written, a checkbox as its on_state (or /Off)."""
    by_line = {f.line: f for f in pack.fields}
    dump: dict[str, str] = {}
    for line, value in values.items():
        field = by_line[line]
        if field.type == "checkbox":
            dump[qualified_field_name(pack, field)] = (field.on_state or "/1") if value else "/Off"
        else:
            dump[qualified_field_name(pack, field)] = str(value)
    return dump


def _part(part: str, box: str | None, rows: list[tuple]) -> dict:
    """One Form 8949 part as {line: value}: the box, each row (description, d, e, code, g) with h = d - e + g as the
    column (h) head prints, and the line 2 totals ("Add the amounts in columns (d), (e), (g), and (h)")."""
    values: dict = {f"{part}.box.{box}": True} if box else {}
    totals = {"d": 0, "e": 0, "g": 0, "h": 0}
    for n, (description, d, e, code, g) in enumerate(rows, 1):
        row = f"{part}.1.row{n:02d}"
        h = d - e + g
        values.update({f"{row}.a": description, f"{row}.d": d, f"{row}.e": e, f"{row}.h": h})
        if code:
            values.update({f"{row}.f": code, f"{row}.g": g})
        for column, amount in (("d", d), ("e", e), ("g", g), ("h", h)):
            totals[column] += amount
    values.update({f"{part}.2.{c}": amount for c, amount in totals.items() if c != "g" or amount})
    return values


def _item(key: str, pack, values: dict) -> FilingItem:
    return FilingItem(form_key=key, pack=pack, fields=_dump(pack, values))


def _checks(report, relation_start: str):
    return [c for c in report.cross_form if c.relation.startswith(relation_start)]


def _status(report, relation: str) -> str:
    (check,) = [c for c in report.cross_form if c.relation == relation]
    return check.status


def _no_fail(report, *sections: str) -> list[str]:
    return [c.detail for name in sections for c in getattr(report, name) if c.status == "FAIL"]


def _investment_relations_ok(report, keys: tuple[str, ...]) -> list[str]:
    """FAILs in the cross_form section and in the relations of the named items."""
    return _no_fail(report, "cross_form") + [
        c.detail for c in report.relations if c.status == "FAIL" and c.relation.split(":", 1)[0] in keys
    ]


# ── the 1b / 9 fixture: two box A pages and one box E page ───────────────────────────────────────────────────────────

# f8949 box A: (1,000 - 1,200) + (2,500 - 2,000 + 100 W) = -200 + 600 = h 400; d 3,500, e 3,200, g 100.
BOX_A_1 = [("10 sh Fictional Co", 1000, 1200, "", 0), ("25 sh Example Corp", 2500, 2000, "W", 100)]
# f8949_2 box A: 700 - 650 = h 50; d 700, e 650.
BOX_A_2 = [("5 sh Sample Inc", 700, 650, "", 0)]
# f8949_3 box E: 4,000 - 6,500 = h -2,500; d 4,000, e 6,500.
BOX_E = [("40 sh Demo Holdings", 4000, 6500, "", 0)]
# Schedule D 1b = both box A pages: d 3,500 + 700 = 4,200; e 3,200 + 650 = 3,850; g 100; h 400 + 50 = 450.
# Line 9 = the box E page: d 4,000; e 6,500; h -2,500. 7 = 450; 15 = -2,500; 16 = 450 - 2,500 = -2,050.
SCHED_D = {
    "qof.no": True,
    "1b.d": 4200, "1b.e": 3850, "1b.g": 100, "1b.h": 450, "7": 450,
    "9.d": 4000, "9.e": 6500, "9.h": -2500, "15": -2500,
    "16": -2050, "21": 2050,  # the loss 2,050 is below the $3,000 cap
}


def _three_pages(year: int, *, sched_d: dict | None = SCHED_D, f1040: dict | None = None) -> list[FilingItem]:
    f8949 = _pack(year, "f8949")
    items = [
        _item("f8949", f8949, _part("short_term", "a", BOX_A_1)),
        _item("f8949_2", f8949, _part("short_term", "a", BOX_A_2)),
        _item("f8949_3", f8949, _part("long_term", "e", BOX_E)),
    ]
    if sched_d is not None:
        items.append(_item("sched_d", _pack(year, "sched_d"), sched_d))
    if f1040 is not None:
        items.append(_item("f1040", _pack(year, "f1040"), f1040))
    return items


@pytest.mark.parametrize("year, letters", [(2023, "A"), (2024, "A"), (2025, "A|G")])
def test_two_box_a_pages_and_a_box_e_page_feed_lines_1b_and_9(year, letters):
    report = verify_filing(_three_pages(year, f1040={"filing_status.single": True, _line_7(year): -2050}))
    assert _investment_relations_ok(report, ("f8949", "f8949_2", "f8949_3", "sched_d")) == []
    for column in "degh":
        check = next(c for c in report.cross_form
                     if c.relation == f"sched_d.1b.{column} == sum(f8949[{letters}].short_term.2.{column})")
        assert check.status == "PASS" and check.form_key == "sched_d"
        assert "f8949 box A" in check.detail and "f8949_2 box A" in check.detail
    e_letters = "E" if letters == "A" else "E|K"
    assert _status(report, f"sched_d.9.h == sum(f8949[{e_letters}].long_term.2.h)") == "PASS"
    # Rows no page feeds and Schedule D leaves blank (2, 3, 8b, 10) are not listed.
    assert not [c for c in report.cross_form if c.relation.startswith(("sched_d.2.", "sched_d.3.", "sched_d.8b."))]
    # Line 16 is a loss of 2,050: 21 = min(2,050, 3,000) = 2,050 (single); the 1040 line carries -2,050.
    assert _status(report, "sched_d.21 == min(-sched_d.16, 3000)") == "PASS"
    assert [c.status for c in _checks(report, f"f1040.{_line_7(year)} == ")] == ["PASS"]


@pytest.mark.parametrize("year, named", [(2023, "box A checked"), (2025, "box A or G checked")])
def test_a_one_dollar_difference_fails_and_names_the_box(year, named):
    report = verify_filing(_three_pages(year, sched_d={**SCHED_D, "1b.d": 4201, "1b.h": 451, "7": 451, "16": -2049,
                                                         "21": 2049}))
    failed = [c for c in report.cross_form if c.status == "FAIL"]
    assert [c.relation.split(" == ")[0] for c in failed] == ["sched_d.1b.d", "sched_d.1b.h"]
    assert all(named in c.detail and "f8949 box A" in c.detail for c in failed)
    assert (failed[0].lhs, failed[0].rhs) == (4201, 4200)
    assert not report.ok


def test_a_one_dollar_difference_on_the_long_term_row_fails():
    report = verify_filing(_three_pages(2025, sched_d={**SCHED_D, "9.e": 6501, "9.h": -2501, "15": -2501,
                                                         "16": -2051, "21": 2051}))
    assert [c.relation for c in report.cross_form if c.status == "FAIL"] == [
        "sched_d.9.e == sum(f8949[E|K].long_term.2.e)", "sched_d.9.h == sum(f8949[E|K].long_term.2.h)"]


@pytest.mark.parametrize("year", [2023, 2025])
def test_a_part_with_amounts_and_no_box_fails(year):
    items = _three_pages(year)
    f8949 = _pack(year, "f8949")
    items[1] = _item("f8949_2", f8949, _part("short_term", None, BOX_A_2))
    report = verify_filing(items)
    (no_box,) = [c for c in report.cross_form if c.relation == "f8949_2.short_term.box"]
    assert no_box.status == "FAIL" and "no box" in no_box.detail and no_box.form_key == "f8949_2"
    # Its 700 / 650 / 50 no longer reach line 1b, so the row fails too: 4,200 against 3,500.
    assert _status(report, f"sched_d.1b.d == sum(f8949[{'A' if year == 2023 else 'A|G'}].short_term.2.d)") == "FAIL"


def test_two_boxes_on_one_part_fail():
    items = _three_pages(2025)
    f8949 = _pack(2025, "f8949")
    items[1] = _item("f8949_2", f8949, {**_part("short_term", "a", BOX_A_2), "short_term.box.g": True})
    report = verify_filing(items)
    (both,) = [c for c in report.cross_form if c.relation == "f8949_2.short_term.box"]
    assert both.status == "FAIL" and "A or G" in both.detail
    assert any("short_term.box" in c.group and c.status == "FAIL" for c in report.checkboxes)


def test_box_g_and_box_a_both_feed_line_1b_in_2025():
    # f8949 box A (1099-B): 3,000 - 2,600 = 400. f8949_2 box G (1099-DA, basis reported): 1,200 - 1,500 = -300.
    # Schedule D 1b = d 3,000 + 1,200 = 4,200; e 2,600 + 1,500 = 4,100; h 400 - 300 = 100.
    f8949 = _pack(2025, "f8949")
    items = [
        _item("f8949", f8949, _part("short_term", "a", [("30 sh Fictional Co", 3000, 2600, "", 0)])),
        _item("f8949_2", f8949, _part("short_term", "g", [("0.5 Example Coin", 1200, 1500, "", 0)])),
        _item("sched_d", _pack(2025, "sched_d"),
              {"qof.no": True, "1b.d": 4200, "1b.e": 4100, "1b.h": 100, "7": 100, "16": 100}),
    ]
    report = verify_filing(items)
    assert _investment_relations_ok(report, ("f8949", "f8949_2", "sched_d")) == []
    check = next(c for c in report.cross_form if c.relation == "sched_d.1b.h == sum(f8949[A|G].short_term.2.h)")
    assert check.status == "PASS" and "f8949 box A 400 + f8949_2 box G -300" in check.detail


def test_a_box_g_page_is_not_a_2024_box():
    # 2024's Form 8949 prints boxes A-F only: the pack has no short_term.box.g line to check.
    assert "short_term.box.g" not in {f.line for f in _pack(2024, "f8949").fields}
    assert {"short_term.box.g", "long_term.box.l"} <= {f.line for f in _pack(2025, "f8949").fields}


def test_form_8949_without_schedule_d_is_skipped_with_a_caution():
    report = verify_filing(_three_pages(2025, sched_d=None, f1040={"filing_status.single": True, "7a": -2050}))
    assert _no_fail(report, "cross_form") == []
    row_1b = next(c for c in report.cross_form if c.relation == "sched_d.1b == sum(f8949[A|G].short_term.2)")
    assert row_1b.status == "SKIPPED"
    assert "no Schedule D" in row_1b.detail and "caution" in row_1b.detail
    assert "f8949 short_term.2.d 3500" in row_1b.detail and "f8949_2 short_term.2.h 50" in row_1b.detail
    assert _status(report, "sched_d.9 == sum(f8949[E|K].long_term.2)") == "SKIPPED"
    (line_7a,) = _checks(report, "f1040.7a == ")
    assert line_7a.status == "SKIPPED" and "caution: line 7a is -2050" in line_7a.detail


def test_a_nonzero_schedule_d_row_without_form_8949_is_skipped_with_a_caution():
    report = verify_filing([_item("sched_d", _pack(2025, "sched_d"), SCHED_D)])
    (row_1b,) = _checks(report, "sched_d.1b ")
    assert row_1b.status == "SKIPPED" and "no Form 8949" in row_1b.detail and "1b.d is 4200" in row_1b.detail
    assert _status(report, "f1040.capital_gain == sched_d.16 or -sched_d.21") == "SKIPPED"


def test_a_schedule_d_from_lines_1a_and_8a_only_needs_no_form_8949():
    # Exception 1 totals only: 1a 5,000 - 4,000 = 1,000; 8a 2,000 - 2,500 = -500; 16 = 500 -> 1040 line 7a 500.
    sched_d = {"qof.no": True, "1a.d": 5000, "1a.e": 4000, "1a.h": 1000, "7": 1000,
               "8a.d": 2000, "8a.e": 2500, "8a.h": -500, "15": -500, "16": 500, "17.no": True, "22.no": True}
    report = verify_filing([_item("sched_d", _pack(2025, "sched_d"), sched_d),
                            _item("f1040", _pack(2025, "f1040"), {"filing_status.single": True, "7a": 500})])
    assert [c.relation for c in report.cross_form if "sum(f8949" in c.relation] == []
    assert _investment_relations_ok(report, ("sched_d",)) == []


def test_a_form_1040_alone_gets_a_check_only_when_its_capital_gain_line_is_nonzero():
    f1040 = _pack(2025, "f1040")
    quiet = verify_filing([_item("f1040", f1040, {"filing_status.single": True})])
    assert _checks(quiet, "f1040.7a") == []
    distributions = verify_filing([_item("f1040", f1040, {"filing_status.single": True, "7a": 300})])
    (check,) = _checks(distributions, "f1040.7a")
    assert check.status == "SKIPPED" and "not required" in check.detail


# ── the Form 1040 capital gain line and the line 21 cap ──────────────────────────────────────────────────────────────


def _sched_d_and_1040(year: int, sched_d: dict, line_7: int | None, status: str = "single") -> list[FilingItem]:
    f1040 = {f"filing_status.{status}": True}
    if line_7 is not None:
        f1040[_line_7(year)] = line_7
    return [_item("sched_d", _pack(year, "sched_d"), {"qof.no": True, **sched_d}),
            _item("f1040", _pack(year, "f1040"), f1040)]


# A gain: 1b h 1,800 -> 7 = 1,800, 16 = 1,800, carried as is.
GAIN = {"1b.d": 5000, "1b.e": 3200, "1b.h": 1800, "7": 1800, "16": 1800, "17.no": True, "22.no": True}
# A loss: 1b h -5,000 -> 7 = -5,000, 16 = -5,000; 21 = min(5,000, 3,000) = 3,000; the 1040 line carries -3,000.
LOSS = {"1b.d": 1000, "1b.e": 6000, "1b.h": -5000, "7": -5000, "16": -5000, "21": 3000, "22.no": True}
# Zero: 1b h 600 and 8b h -600 -> 7 = 600, 15 = -600, 16 = 0; the 1040 line is 0.
ZERO = {"1b.d": 1600, "1b.e": 1000, "1b.h": 600, "7": 600, "8b.d": 400, "8b.e": 1000, "8b.h": -600, "15": -600,
        "16": 0, "22.no": True}


@pytest.mark.parametrize("year", [2023, 2024, 2025])
@pytest.mark.parametrize("case, sched_d, line_7", [
    ("gain", GAIN, 1800),
    ("loss, 21 written positive", LOSS, -3000),
    ("loss, 21 written negative", {**LOSS, "21": -3000}, -3000),
    ("zero", ZERO, 0),
    ("zero, line left blank", ZERO, None),
])
def test_the_form_1040_capital_gain_line_passes(year, case, sched_d, line_7):
    report = verify_filing(_sched_d_and_1040(year, sched_d, line_7))
    (check,) = _checks(report, f"f1040.{_line_7(year)} == ")
    assert check.status == "PASS", check.detail
    # Line 16 is the only Schedule D line these returns carry past Part II, so no 8949 rule fires; 1b / 8b are
    # reported SKIPPED (no Form 8949 in the filing), never FAIL.
    assert _no_fail(report, "cross_form") == []
    assert [c.detail for c in report.relations if c.status == "FAIL" and c.relation.startswith("sched_d:")] == []


@pytest.mark.parametrize("year", [2023, 2025])
@pytest.mark.parametrize("sched_d, wrong", [
    (GAIN, 1799),           # a dollar short of line 16
    (LOSS, -5000),          # the uncapped loss of line 16
    (LOSS, 3000),           # the cap without its minus sign
    (ZERO, 600),            # line 7 instead of line 16
])
def test_a_wrong_form_1040_capital_gain_line_fails(year, sched_d, wrong):
    report = verify_filing(_sched_d_and_1040(year, sched_d, wrong))
    (check,) = _checks(report, f"f1040.{_line_7(year)} == ")
    assert check.status == "FAIL" and check.form_key == "f1040"
    assert f"line {_line_7(year)} is {wrong}" in check.detail


@pytest.mark.parametrize("year", [2023, 2025])
def test_the_married_filing_separately_cap_is_1500(year):
    # A loss of 5,000 married filing separately: 21 = min(5,000, 1,500) = 1,500; the 1040 line -1,500.
    good = verify_filing(_sched_d_and_1040(year, {**LOSS, "21": 1500}, -1500, status="mfs"))
    assert _status(good, "sched_d.21 == min(-sched_d.16, 1500)") == "PASS"
    assert _no_fail(good, "cross_form") == []
    # The $3,000 cap of the other statuses, carried consistently to the 1040: line 7a agrees with line 21, but line 21
    # is wrong for a separate return.
    wrong = verify_filing(_sched_d_and_1040(year, LOSS, -3000, status="mfs"))
    assert [c.status for c in _checks(wrong, f"f1040.{_line_7(year)} == ")] == ["PASS"]
    (cap,) = [c for c in wrong.cross_form if c.relation == "sched_d.21 == min(-sched_d.16, 1500)"]
    assert cap.status == "FAIL" and (cap.lhs, cap.rhs) == (3000, 1500) and "married filing separately" in cap.detail


def test_half_of_the_cap_for_a_head_of_household_is_not_called_wrong():
    """IRC 1211(b)(1): the lower cap is for a married person's separate return, whatever the status is for the rates. The
    return does not say who is married, so 1,500 is left open; any other amount is still wrong."""
    relation = "sched_d.21 == min(-sched_d.16, 3000)"
    for amount, status in ((3000, "PASS"), (1500, "SKIPPED"), (2000, "FAIL")):
        report = verify_filing(_sched_d_and_1040(2025, {**LOSS, "21": amount}, -amount, status="hoh"))
        assert _status(report, relation) == status
    assert _status(verify_filing(_sched_d_and_1040(2025, {**LOSS, "21": 1500}, -1500)), relation) == "FAIL"  # single


def test_a_loss_below_the_cap_is_the_whole_loss():
    # A loss of 1,000: 21 = min(1,000, 3,000) = 1,000; a 21 of 3,000 claims more than the loss.
    small = {"1b.d": 1000, "1b.e": 2000, "1b.h": -1000, "7": -1000, "16": -1000, "21": 1000, "22.no": True}
    assert _status(verify_filing(_sched_d_and_1040(2025, small, -1000)), "sched_d.21 == min(-sched_d.16, 3000)") \
        == "PASS"
    over = verify_filing(_sched_d_and_1040(2025, {**small, "21": 3000}, -3000))
    assert _status(over, "sched_d.21 == min(-sched_d.16, 3000)") == "FAIL"


def test_a_loss_with_line_21_blank_fails():
    # "21 If line 16 is a loss, enter here ...": the 1040 line blank agrees with a blank line 21, the cap check does not.
    report = verify_filing(_sched_d_and_1040(2025, {k: v for k, v in LOSS.items() if k != "21"}, None))
    (cap,) = [c for c in report.cross_form if c.relation == "sched_d.21 == min(-sched_d.16, 3000)"]
    assert cap.status == "FAIL" and cap.blank_as_zero == ["sched_d.21"]


def test_line_21_on_a_gain_fails():
    report = verify_filing(_sched_d_and_1040(2025, {**GAIN, "21": 1800}, 1800))
    (check,) = _checks(report, "sched_d.21 == 0 when")
    assert check.status == "FAIL" and "not a loss" in check.detail


def test_without_a_filing_status_the_cap_is_bounded_not_guessed():
    # No Form 1040 in the filing, a loss of 5,000: a 21 of 3,000 (every status but separate) cannot be judged ->
    # SKIPPED; one that is neither 1,500 nor 3,000 is wrong under every filing status -> FAIL.
    alone = verify_filing([_item("sched_d", _pack(2025, "sched_d"), {"qof.no": True, **LOSS})])
    (cap,) = _checks(alone, "sched_d.21 == min(")
    assert cap.status == "SKIPPED" and "filing status" in cap.detail
    over = verify_filing([_item("sched_d", _pack(2025, "sched_d"), {"qof.no": True, **LOSS, "21": 5000})])
    assert [c.status for c in _checks(over, "sched_d.21 == min(")] == ["FAIL"]


# The ways a filing leaves no filing status to read: Schedule D alone, a Form 1040-NR filing, a Form 1040 with no box.
_NO_STATUS = {
    "sched_d alone": [],
    "with a Form 1040-NR": [("f1040nr", {})],
    "with a Form 1040, no status checked": [("f1040", {})],
}


def _line_21_without_a_status(loss: int, line_21: int, companion: str = "sched_d alone"):
    """Schedule D with a 1b loss carried to line 16 and the given line 21, and no filing status to read."""
    sched_d = {"qof.no": True, "1b.d": 1000, "1b.e": 1000 + loss, "1b.h": -loss, "7": -loss, "16": -loss,
               "21": line_21, "22.no": True}
    items = [_item("sched_d", _pack(2025, "sched_d"), sched_d)]
    items += [_item(key, _pack(2025, key), values) for key, values in _NO_STATUS[companion]]
    (cap,) = _checks(verify_filing(items), "sched_d.21 == min(")
    return cap


@pytest.mark.parametrize("companion", list(_NO_STATUS))
def test_without_a_filing_status_a_line_21_between_the_two_amounts_fails(companion):
    # Review V2: a loss of 2,500 -> line 21 is min(2,500, 1,500) = 1,500 (separate) or min(2,500, 3,000) = 2,500;
    # 2,000 is neither, so it is wrong under every filing status.
    cap = _line_21_without_a_status(2500, 2000, companion)
    assert cap.status == "FAIL" and (cap.lhs, cap.rhs) == (2000, 2500)
    assert "1500 or 2500 by filing status, never 2000" in cap.detail


@pytest.mark.parametrize("line_21, other", [(1500, 2500), (2500, 1500)])
def test_without_a_filing_status_a_line_21_equal_to_one_amount_is_skipped(line_21, other):
    # Review V2: a loss of 2,500 with line 21 at 1,500 (separate) or 2,500 (every other status) needs the status.
    cap = _line_21_without_a_status(2500, line_21)
    assert cap.status == "SKIPPED"
    assert "the amount for every other status is min(loss, 3,000) = 2500" in cap.detail
    assert "married filing separately is min(loss, 1,500) = 1500" in cap.detail
    assert "cap for every other status" not in cap.detail


@pytest.mark.parametrize("companion", list(_NO_STATUS))
def test_without_a_filing_status_a_loss_of_1500_or_less_passes_when_line_21_is_the_loss(companion):
    # Review V2: a loss of 800 -> min(800, 1,500) == min(800, 3,000) == 800 whatever the status: PASS, not SKIPPED.
    cap = _line_21_without_a_status(800, 800, companion)
    assert cap.status == "PASS" and (cap.lhs, cap.rhs) == (800, 800)
    assert "filing status is not needed" in cap.detail
    # The edge: a loss of exactly 1,500 is 1,500 under every status.
    assert _line_21_without_a_status(1500, 1500).status == "PASS"
    # Any other line 21 on a small loss FAILs and names the one amount.
    wrong = _line_21_without_a_status(800, 700)
    assert wrong.status == "FAIL" and "800 under every filing status, never 700" in wrong.detail


def test_a_1040_nr_filing_is_skipped_with_a_note():
    report = verify_filing([
        _item("sched_d", _pack(2025, "sched_d"), {"qof.no": True, **GAIN}),
        _item("f1040nr", _pack(2025, "f1040nr"), {}),
    ])
    (nr,) = _checks(report, "f1040nr.capital_gain")
    assert nr.status == "SKIPPED" and "1040-NR" in nr.detail


# ── anomalies: the wrong year, a page attached twice, two Schedule D ─────────────────────────────────────────────────


def test_a_form_8949_of_another_year_fails_and_is_not_counted():
    items = _three_pages(2025)
    items[1] = _item("f8949_2", _pack(2024, "f8949"), _part("short_term", "a", BOX_A_2))
    report = verify_filing(items)
    (year,) = [c for c in report.cross_form if c.relation == "f8949_2.tax_year == sched_d.tax_year"]
    assert year.status == "FAIL" and "2024" in year.detail
    assert _status(report, "sched_d.1b.d == sum(f8949[A|G].short_term.2.d)") == "FAIL"  # 4,200 against 3,500


def test_a_repeated_page_that_schedule_d_counts_is_skipped_with_a_caution_and_counted():
    # Review V1 (changes what the former test_the_same_page_attached_twice_fails pinned): f8949_4 repeats f8949's box A
    # page row for row. Identical pages can be separate sales, so the repeat is SKIPPED with a caution, never FAIL,
    # and the page IS counted. Schedule D figured with both pages (1b d 4,200 + 3,500 = 7,700; e 3,850 + 3,200 =
    # 7,050; g 100 + 100 = 200; h 450 + 400 = 850; 7 = 850; 16 = 850 - 2,500 = -1,650; 21 = 1,650) therefore passes.
    f8949 = _pack(2025, "f8949")
    items = _three_pages(2025, sched_d={**SCHED_D, "1b.d": 7700, "1b.e": 7050, "1b.g": 200, "1b.h": 850, "7": 850,
                                        "16": -1650, "21": 1650})
    items.append(_item("f8949_4", f8949, _part("short_term", "a", BOX_A_1)))
    report = verify_filing(items)
    (dup,) = [c for c in report.cross_form if c.relation == "f8949_4.short_term != f8949.short_term"]
    assert dup.status == "SKIPPED" and dup.form_key == "f8949_4"
    assert "attached twice" in dup.detail and "CONFIRM" in dup.detail
    assert "counted toward Schedule D line 1b" in dup.detail
    check = next(c for c in report.cross_form if c.relation == "sched_d.1b.d == sum(f8949[A|G].short_term.2.d)")
    assert check.status == "PASS" and (check.lhs, check.rhs) == (7700, 7700) and "f8949_4 box A 3500" in check.detail
    assert _investment_relations_ok(report, ("f8949", "f8949_2", "f8949_3", "f8949_4", "sched_d")) == []


def test_a_page_attached_twice_that_schedule_d_counts_once_fails_the_schedule_d_row():
    # Review V1: a re-imported statement calc did not count. f8949_4 repeats f8949's box A page; Schedule D line 1b
    # holds the pages counted once (d 4,200). The repeat is only SKIPPED, but the page is counted, so line 1b against
    # every page (4,200 + 3,500 = 7,700) FAILs and the filing is not ok.
    f8949 = _pack(2025, "f8949")
    items = _three_pages(2025)
    items.append(_item("f8949_4", f8949, _part("short_term", "a", BOX_A_1)))
    report = verify_filing(items)
    assert _status(report, "f8949_4.short_term != f8949.short_term") == "SKIPPED"
    failed = {c.relation: (c.lhs, c.rhs) for c in report.cross_form if c.status == "FAIL"}
    assert failed == {
        "sched_d.1b.d == sum(f8949[A|G].short_term.2.d)": (4200, 7700),
        "sched_d.1b.e == sum(f8949[A|G].short_term.2.e)": (3850, 7050),
        "sched_d.1b.g == sum(f8949[A|G].short_term.2.g)": (100, 200),
        "sched_d.1b.h == sum(f8949[A|G].short_term.2.h)": (450, 850),
    }
    assert not report.ok


# The same SSN and name on every item, with the Form 8949 page 2 header mirrors fill_form builds.
_IDENTITY = {"name": "[NAME]", "identifying_number": "999881234"}
_F8949_MIRRORS = {"page2_name": "[NAME]", "page2_identifying_number": "999881234"}


def test_two_identical_full_pages_from_allow_identical_lots_pass_and_line_2_counts_both():
    # Review V1 / e2e E5: 22 identical box B sales (1099-B, basis not reported) the filer confirmed with
    # allow_identical. calc form_8949 lays them out 11 to a page: two identical pages, each d 11 x 1,100 = 12,100,
    # e 11 x 1,000 = 11,000, h 1,100. Schedule D line 2 = both pages: d 24,200, e 22,000, h 2,200; 7 = 16 = 2,200
    # (a gain, no line 21).
    lots = [dict(id=f"L{n}", source=f"Sample Bank 01 1099-B 2025, row {n}", description="100 sh SAMPLE",
                 date_acquired="2025-01-02", date_sold="2025-06-02", proceeds=1100, cost_basis=1000,
                 reported_on="1099-B", basis_reported_to_irs=False, allow_identical=True) for n in range(1, 23)]
    r8 = form_8949(2025, lots)
    assert [(p.form_key, p.box, p.totals["d"], p.totals["h"]) for p in r8.pages] == [
        ("f8949", "B", 12100, 1100), ("f8949_2", "B", 12100, 1100)]
    sd = schedule_d(2025, "single", qof_disposed=False, **r8.schedule_d_input, has_qualified_dividends=False)
    assert (sd.lines["2.d"], sd.lines["2.e"], sd.lines["2.h"], sd.lines["16"]) == (24200, 22000, 2200, 2200)
    f8949 = _pack(2025, "f8949")
    items = [_item(c.form_key, f8949, {**_IDENTITY, **_F8949_MIRRORS, **c.lines}) for c in r8.copies]
    items.append(_item("sched_d", _pack(2025, "sched_d"), {**_IDENTITY, **sd.lines}))
    independent = {**{c.form_key: c.independent for c in r8.copies}, "sched_d": sd.independent}
    report = verify_filing(items, independent=independent)
    assert report.ok, _no_fail(report, "cross_form", "relations", "identity", "checkboxes", "recompute")
    assert _status(report, "f8949_2.short_term != f8949.short_term") == "SKIPPED"
    for column, total in (("d", 24200), ("e", 22000), ("h", 2200)):
        relation = f"sched_d.2.{column} == sum(f8949[B|H].short_term.2.{column})"
        check = next(c for c in report.cross_form if c.relation == relation)
        assert check.status == "PASS" and (check.lhs, check.rhs) == (total, total)
        assert "f8949 box B" in check.detail and "f8949_2 box B" in check.detail


def test_spouse_separate_pages_with_the_same_trade_both_count():
    # Review V1: i8949 (2025) "You and your spouse may list your transactions on separate forms or you may combine
    # them. However, you must include on your Schedule D the totals from all Forms 8949 for both you and your spouse."
    # Each spouse's box B page holds one 10 sh trade, 1,100 - 1,000 = 100: line 2 = d 2,200, e 2,000, h 200.
    f8949 = _pack(2025, "f8949")
    trade = [("10 sh Sample Index Fund", 1100, 1000, "", 0)]
    items = [
        _item("f8949", f8949, _part("short_term", "b", trade)),
        _item("f8949_spouse", f8949, _part("short_term", "b", trade)),
        _item("sched_d", _pack(2025, "sched_d"), {"qof.no": True, "2.d": 2200, "2.e": 2000, "2.h": 200, "7": 200,
                                                  "16": 200, "17.no": True, "22.no": True}),
    ]
    report = verify_filing(items)
    assert _status(report, "f8949_spouse.short_term != f8949.short_term") == "SKIPPED"
    assert _investment_relations_ok(report, ("f8949", "f8949_spouse", "sched_d")) == []
    assert _status(report, "sched_d.2.d == sum(f8949[B|H].short_term.2.d)") == "PASS"


def test_identical_rows_under_different_boxes_are_not_a_duplicate():
    # The same sale amounts on a box A page and a box B page are two different reporting statements, not a re-import.
    f8949 = _pack(2025, "f8949")
    items = [
        _item("f8949", f8949, _part("short_term", "a", BOX_A_2)),
        _item("f8949_2", f8949, _part("short_term", "b", BOX_A_2)),
        _item("sched_d", _pack(2025, "sched_d"), {"qof.no": True, "1b.d": 700, "1b.e": 650, "1b.h": 50,
                                                  "2.d": 700, "2.e": 650, "2.h": 50, "7": 100, "16": 100}),
    ]
    assert _investment_relations_ok(verify_filing(items), ("f8949", "f8949_2", "sched_d")) == []


def test_two_schedule_d_items_fail():
    items = _three_pages(2025)
    items.append(_item("sched_d_2", _pack(2025, "sched_d"), SCHED_D))
    report = verify_filing(items)
    (check,) = [c for c in report.cross_form if c.relation == "one Schedule D per return"]
    assert check.status == "FAIL" and "sched_d, sched_d_2" in check.detail


def test_a_form_1040_of_another_year_fails():
    items = _three_pages(2025, f1040=None)
    items.append(_item("f1040", _pack(2024, "f1040"), {"filing_status.single": True, "7": -2050}))
    report = verify_filing(items)
    assert _status(report, "f1040.tax_year == sched_d.tax_year") == "FAIL"


# ── identity: one SSN written with or without dashes ─────────────────────────────────────────────────────────────────

# Schedule D's header prints "Your social security number" and Form 8949's "Social security number or taxpayer
# identification number": the same filer's SSN. The f8949 and f1040 packs carry `format: ssn_digits_only` (the box
# holds 999881234); the sched_d and sched_b packs do not, so a dashed entry stays as typed there.


def _ssn_filing(sched_d_ssn: str, sched_b_ssn: str | None = None) -> list[FilingItem]:
    items = [
        _item("f8949", _pack(2025, "f8949"), {"name": "[NAME]", "identifying_number": "999-88-1234",
                                              **_part("short_term", "a", BOX_A_2)}),
        _item("sched_d", _pack(2025, "sched_d"), {"name": "[NAME]", "identifying_number": sched_d_ssn, "qof.no": True,
                                                  "1b.d": 700, "1b.e": 650, "1b.h": 50, "7": 50, "16": 50}),
        _item("f1040", _pack(2025, "f1040"), {"identifying_number": "999881234", "filing_status.single": True,
                                              "7a": 50}),
    ]
    if sched_b_ssn is not None:
        items.append(_item("sched_b", _pack(2025, "sched_b"), {"name": "[NAME]", "identifying_number": sched_b_ssn}))
    return items


def _identity(report, field: str):
    (check,) = [c for c in report.identity if c.field == field]
    return check


def test_an_ssn_with_dashes_or_spaces_on_schedules_d_and_b_matches_the_digits_on_form_8949_and_1040():
    # e2e E1: '999-88-1234' on Schedule D and '999 88 1234' on Schedule B are 999881234, the number the Form 8949 and
    # Form 1040 boxes hold.
    report = verify_filing(_ssn_filing("999-88-1234", "999 88 1234"))
    check = _identity(report, "identifying_number")
    assert check.status == "PASS", check.detail
    assert check.values == {"f8949": "999881234", "sched_d": "999-88-1234", "f1040": "999881234",
                            "sched_b": "999 88 1234"}
    assert "compared as SSN digits" in check.detail


@pytest.mark.parametrize("sched_d_ssn", ["999-88-1235", "999-88-123", "NRA", "999-88-1234-0"])
def test_a_different_or_malformed_ssn_still_fails_the_identity_check(sched_d_ssn):
    # A different number, 8 digits, 'NRA' or 10 digits is not the 9-digit SSN on the other forms: compared as written.
    check = _identity(verify_filing(_ssn_filing(sched_d_ssn)), "identifying_number")
    assert check.status == "FAIL" and "differs across the filing" in check.detail
    assert "compared as SSN digits" not in check.detail


def test_identity_lines_other_than_an_ssn_still_compare_as_written():
    # The digits rule is for SSN / TIN lines only: a name that differs by a hyphen still differs.
    items = _ssn_filing("999881234")
    items[1] = _item("sched_d", _pack(2025, "sched_d"), {"name": "[NAME]-X", "identifying_number": "999881234",
                                                         "qof.no": True, "1b.d": 700, "1b.e": 650, "1b.h": 50,
                                                         "7": 50, "16": 50})
    items[0] = _item("f8949", _pack(2025, "f8949"), {"name": "[NAME] X", "identifying_number": "999881234",
                                                     **_part("short_term", "a", BOX_A_2)})
    report = verify_filing(items)
    assert _identity(report, "name").status == "FAIL"
    assert _identity(report, "identifying_number").status == "PASS"


def test_which_identity_lines_compare_as_ssn_digits():
    items = _ssn_filing("999881234")
    assert _is_ssn_identity_line("identifying_number", [])
    assert _is_ssn_identity_line("spouse.identifying_number", []) and _is_ssn_identity_line("spouse_ssn", [])
    # Any line some item's pack formats as an SSN: Form 8949's page 2 header box carries format ssn_digits_only.
    assert _is_ssn_identity_line("page2_identifying_number", items)
    assert not _is_ssn_identity_line("page2_identifying_number", items[1:])  # no Form 8949: nothing formats it
    assert not _is_ssn_identity_line("name", items)
    assert not _is_ssn_identity_line("mailing_address.zip", items)


# ── acceptance case S2 (TY2025, married filing separately), on synthetic fields ─────────────────────────────────────

# Box A, 12 lots of 10 sh SAME at 900 proceeds / 1,000 basis; T3 and T4 carry code W 100 (h 0). Eleven rows to a page:
# page 1 (T3-T13) d 11 x 900 = 9,900, e 11,000, g 200, h 2 x 0 + 9 x -100 = -900; page 2 (T14) d 900, e 1,000, h -100.
S2_BOX_A_P1 = [(f"10 sh SAME lot T{n}", 900, 1000, "W" if n in (3, 4) else "", 100 if n in (3, 4) else 0)
               for n in range(3, 14)]
S2_BOX_A_P2 = [("10 sh SAME lot T14", 900, 1000, "", 0)]
S2_BOX_E = [("100 sh OLDCO", 3000, 9000, "", 0)]      # T17: h -6,000
S2_BOX_F = [("Gifted shares ZERO", 500, 0, "", 0)]    # T18: basis an explicit 0, h 500
# Schedule D: 1a (T1, T2, T16) d 5,000.40 + 1,000 + 900 = 6,900.40 -> 6,900; e 4,800.10 + 1,500 + 1,000 = 7,300.10 ->
# 7,300; h -400. 1b d 9,900 + 900 = 10,800; e 11,000 + 1,000 = 12,000; g 200; h -900 - 100 = -1,000.
# 6 = 500 (carryover); 7 = -400 - 1,000 - 500 = -1,900. 8a (T15) 900 - 700 = 200; 9 (box E) d 3,000 e 9,000 h -6,000;
# 10 (box F) d 500 e 0 h 500; 13 = 300; 15 = 200 - 6,000 + 500 + 300 = -5,000. 16 = -1,900 - 5,000 = -6,900.
# 21 = min(6,900, 1,500 MFS) = 1,500; Form 1040 line 7a = -1,500.
S2_SCHED_D = {
    "qof.no": True,
    "1a.d": 6900, "1a.e": 7300, "1a.h": -400,
    "1b.d": 10800, "1b.e": 12000, "1b.g": 200, "1b.h": -1000,
    "6": 500, "7": -1900,
    "8a.d": 900, "8a.e": 700, "8a.h": 200,
    "9.d": 3000, "9.e": 9000, "9.h": -6000,
    "10.d": 500, "10.e": 0, "10.h": 500,
    "13": 300, "15": -5000, "16": -6900, "21": 1500, "22.no": True,
}


def _s2_values() -> tuple[dict, dict]:
    copy_1 = {**_part("short_term", "a", S2_BOX_A_P1), **_part("long_term", "e", S2_BOX_E)}
    copy_2 = {**_part("short_term", "a", S2_BOX_A_P2), **_part("long_term", "f", S2_BOX_F)}
    return copy_1, copy_2


def test_s2_the_page_totals_are_the_contract_numbers():
    copy_1, copy_2 = _s2_values()
    assert [copy_1[f"short_term.2.{c}"] for c in "degh"] == [9900, 11000, 200, -900]
    assert [copy_2[f"short_term.2.{c}"] for c in "deh"] == [900, 1000, -100]
    assert [copy_1[f"long_term.2.{c}"] for c in "deh"] == [3000, 9000, -6000]
    assert [copy_2[f"long_term.2.{c}"] for c in "deh"] == [500, 0, 500]


def test_s2_passes_end_to_end_on_synthetic_fields():
    copy_1, copy_2 = _s2_values()
    f8949 = _pack(2025, "f8949")
    report = verify_filing([
        _item("f8949", f8949, copy_1),
        _item("f8949_2", f8949, copy_2),
        _item("sched_d", _pack(2025, "sched_d"), S2_SCHED_D),
        _item("f1040", _pack(2025, "f1040"), {"filing_status.mfs": True, "7a": -1500}),
    ])
    assert _investment_relations_ok(report, ("f8949", "f8949_2", "sched_d")) == []
    passed = {c.relation for c in report.cross_form if c.status == "PASS"}
    for row, part, letters in (("1b", "short_term", "A|G"), ("9", "long_term", "E|K"), ("10", "long_term", "F|L")):
        for column in "degh":
            assert f"sched_d.{row}.{column} == sum(f8949[{letters}].{part}.2.{column})" in passed
    assert "sched_d.21 == min(-sched_d.16, 1500)" in passed
    (line_7a,) = _checks(report, "f1040.7a == ")
    assert line_7a.status == "PASS" and (line_7a.lhs, line_7a.rhs) == (-1500, -1500)
    # The explicit zero basis is read as zero, not as a blank.
    row_10e = next(c for c in report.cross_form if c.relation.startswith("sched_d.10.e "))
    assert row_10e.blank_as_zero == []


def test_s2_with_the_box_f_page_dropped_fails_line_10():
    copy_1, copy_2 = _s2_values()
    copy_2 = {k: v for k, v in copy_2.items() if not k.startswith("long_term.")}
    f8949 = _pack(2025, "f8949")
    report = verify_filing([
        _item("f8949", f8949, copy_1), _item("f8949_2", f8949, copy_2),
        _item("sched_d", _pack(2025, "sched_d"), S2_SCHED_D),
        _item("f1040", _pack(2025, "f1040"), {"filing_status.mfs": True, "7a": -1500}),
    ])
    failed = {c.relation for c in report.cross_form if c.status == "FAIL"}
    assert failed == {"sched_d.10.d == sum(f8949[F|L].long_term.2.d)", "sched_d.10.h == sum(f8949[F|L].long_term.2.h)"}


# ── acceptance case S3 (TY2026 rehearsal, cross-year carryover) ─────────────────────────────────────────────────────

def test_s3_a_2026_rehearsal_filing_with_the_carryover():
    # S2's carryover enters 2026 lines 6 (400) and 14 (5,000); one 2026 box D lot 2,000 - 1,200 = 800 on Form 8949
    # (the 2026 DRAFT pack, rehearsal) -> 8b h 800. 7 = -400; 15 = 800 - 5,000 = -4,200; 16 = -4,600;
    # 21 = min(4,600, 3,000) = 3,000 (single); Form 1040 line 7a = -3,000.
    f8949 = _pack(2026, "f8949")
    assert f8949.source_status == "draft"
    items = [
        _item("f8949", f8949, _part("long_term", "d", [("20 sh Fictional Co", 2000, 1200, "", 0)])),
        _item("sched_d", _pack(2026, "sched_d"), {
            "qof.no": True, "6": 400, "7": -400, "8b.d": 2000, "8b.e": 1200, "8b.h": 800, "14": 5000, "15": -4200,
            "16": -4600, "21": 3000, "22.no": True}),
        _item("f1040", _pack(2026, "f1040"), {"filing_status.single": True, "7a": -3000}),
    ]
    with pytest.raises(ProvisionalPackError, match="planning_only"):
        verify_filing(items)  # TY2026 is planning-only: the filing-grade gate refuses it
    report = verify_filing(items, rehearsal=True)
    assert _investment_relations_ok(report, ("f8949", "sched_d")) == []
    assert _status(report, "sched_d.8b.h == sum(f8949[D|J].long_term.2.h)") == "PASS"
    assert _status(report, "sched_d.21 == min(-sched_d.16, 3000)") == "PASS"
    assert [c.status for c in _checks(report, "f1040.7a == ")] == ["PASS"]


@pytest.mark.parametrize("year", [2023, 2024, 2026])
def test_lines_7_and_15_are_declared_as_in_2025(year):
    assert {"7 == 1a.h + 1b.h + 2.h + 3.h + 4 + 5 - max(6, -6)",
            "15 == 8a.h + 8b.h + 9.h + 10.h + 11 + 12 + 13 - max(14, -14)"} <= set(_pack(year, "sched_d").relations)
    assert _pack(year, "sched_d").cross_form == []


@pytest.mark.parametrize("year", [2023, 2024, 2026])
def test_line_7_and_15_relations_fail_a_dollar_off(year):
    sched_d = {**S2_SCHED_D, "7": -1901}
    report = verify_filing([_item("sched_d", _pack(year, "sched_d"), sched_d)], rehearsal=year == 2026)
    failed = {c.relation for c in report.relations if c.status == "FAIL"}
    assert failed == {"sched_d: 7 == 1a.h + 1b.h + 2.h + 3.h + 4 + 5 - max(6, -6)", "sched_d: 16 == 7 + 15"}
    sched_d = {**S2_SCHED_D, "15": -4999, "16": -6899}
    report = verify_filing([_item("sched_d", _pack(year, "sched_d"), sched_d)], rehearsal=year == 2026)
    failed = {c.relation for c in report.relations if c.status == "FAIL"}
    assert failed == {"sched_d: 15 == 8a.h + 8b.h + 9.h + 10.h + 11 + 12 + 13 - max(14, -14)"}


# ── a real-PDF round trip on the cached 2025 blanks ──────────────────────────────────────────────────────────────────


def _cached_blank(pack):
    path = cached_blank_path(pack.source_url, pack.pdf_sha256)
    if path is None:
        pytest.skip(f"the {pack.form} {pack.tax_year} blank is not cached — warm it with fetch_blank({pack.source_url})")
    return path


def test_s2_round_trips_through_the_cached_2025_blanks(tmp_path):
    copy_1, copy_2 = _s2_values()
    names = {"name": "Avery Example", "identifying_number": "999881234"}
    f8949, sched_d, f1040 = _pack(2025, "f8949"), _pack(2025, "sched_d"), _pack(2025, "f1040")
    filled = {}
    for key, pack, values in (("f8949", f8949, {**names, **copy_1}), ("f8949_2", f8949, {**names, **copy_2}),
                              ("sched_d", sched_d, {**names, **S2_SCHED_D}),
                              ("f1040", f1040, {"filing_status.mfs": True, "7a": -1500})):
        out = tmp_path / f"{key}.pdf"
        fill_form(pack, values, _cached_blank(pack), out)
        filled[key] = FilingItem(form_key=key, pack=pack, pdf_path=out)
    report = verify_filing(list(filled.values()))
    assert _investment_relations_ok(report, ("f8949", "f8949_2", "sched_d")) == []
    assert _status(report, "sched_d.1b.g == sum(f8949[A|G].short_term.2.g)") == "PASS"
    assert _status(report, "sched_d.21 == min(-sched_d.16, 1500)") == "PASS"
    # Refill copy 2 with its box F unchecked: the long-term page's 500 no longer reaches line 10.
    copy_2_no_box = {k: v for k, v in copy_2.items() if k != "long_term.box.f"}
    out = tmp_path / "f8949_2_no_box.pdf"
    fill_form(f8949, {**names, **copy_2_no_box}, _cached_blank(f8949), out)
    report = verify_filing([*(filled[k] for k in ("f8949", "sched_d", "f1040")),
                            FilingItem(form_key="f8949_2", pack=f8949, pdf_path=out)])
    assert _status(report, "f8949_2.long_term.box") == "FAIL"
    assert _status(report, "sched_d.10.h == sum(f8949[F|L].long_term.2.h)") == "FAIL"
