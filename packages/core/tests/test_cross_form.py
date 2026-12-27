"""The rules between forms, and the cases that only the table of ``cross_form.py`` knows.

Each guard has a correct return, worked by hand from the forms, that must not FAIL, and the same return with one wrong amount
that must. Every person and amount is fictitious.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pytest

from taxfill_core import cross_form
from taxfill_core.cross_form import of_two_returns, usual_key
from taxfill_core.discovery import load_form_pack
from taxfill_core.schemas.formpack import load_pack
from taxfill_core.verify import FilingItem, qualified_field_name, verify_filing
from taxfill_core.verify import relations as verify_relations

FORMPACKS = Path(__file__).resolve().parents[3] / "formpacks"
YEARS = (2023, 2024, 2025, 2026)
AGI = {2022: "11", 2023: "11", 2024: "11", 2025: "11a", 2026: "11a"}
LABELS = {"return": "Dual Status Return", "statement": "Dual Status Stmt"}

_pack = lru_cache(maxsize=None)(load_form_pack)


def _item(year: int, key: str, lines: dict[str, object], jurisdiction: str = "federal") -> FilingItem:
    """A filled form. The key is the name of the pack, with '__2' and so on for a further copy; True ticks a box."""
    pack = _pack(key.partition("__")[0], year, jurisdiction)
    by_line = {f.line: f for f in reversed(pack.fields)}
    fields = {qualified_field_name(pack, by_line[line]): (by_line[line].on_state or "/1") if value is True else str(value)
              for line, value in lines.items()}
    return FilingItem(form_key=key, pack=pack, fields=fields)


def _checks(items: list[FilingItem]) -> list:
    return verify_filing(items, rehearsal=items[0].pack.tax_year == 2026).cross_form


def _check(year: int, forms: dict[str, dict[str, object]], key: str, start: str):
    """The one result on ``key`` whose relation begins like this."""
    (found,) = [c for c in _checks([_item(year, k, lines) for k, lines in forms.items()])
                if c.form_key == key and c.relation.startswith(start)]
    return found


def _agi(year: int, amount: int) -> dict[str, object]:
    return {AGI[year]: amount} | ({"11b": amount} if year >= 2025 else {})


# ---------------------------------------------------------------------------
# The table itself
# ---------------------------------------------------------------------------


def test_the_usual_key_of_a_pack_is_the_name_of_its_folder():
    paths = [*FORMPACKS.glob("federal/*/*/pack.yaml"), *FORMPACKS.glob("states/co/*/dr0104/pack.yaml")]
    assert len(paths) > 100
    assert {path.parent.name: usual_key(load_pack(path)) for path in paths} == {path.parent.name: path.parent.name for path in paths}


def test_every_entry_of_the_table_belongs_to_a_rule_of_a_pack():
    packs = [load_pack(path) for path in FORMPACKS.rglob("pack.yaml")]
    ruled = {(pack.form, rule.partition(" == ")[0]) for pack in packs for rule in pack.cross_form}
    assert set(cross_form._LINES) <= ruled
    assert set(cross_form._BESIDE) <= {pack.form for pack in packs if pack.jurisdiction == "federal"}
    on_a_return = [pack for pack in packs if pack.jurisdiction != "federal" and any("== f1040." in r for r in pack.cross_form)]
    assert set(cross_form._STATES) <= {pack.jurisdiction for pack in on_a_return}
    assert cross_form._ANY_FEDERAL_RETURN | set(cross_form._STATUS_CODES) <= {pack.form for pack in on_a_return}
    # The names of forms are the keys, so no two states may share one.
    states = {(pack.form, pack.jurisdiction) for pack in packs if pack.jurisdiction != "federal"}
    assert len({form for form, _ in states}) == len(states)


def test_every_box_that_the_table_names_is_on_the_form_of_every_year():
    without_boxes = set()
    for pack in [load_pack(path) for path in FORMPACKS.glob("states/*/*/*/pack.yaml")]:
        state = cross_form._STATES.get(pack.jurisdiction)
        if state is None or not any("== f1040." in rule for rule in pack.cross_form):
            continue
        lines = {f.line for f in pack.fields}
        assert {line for line, _, _ in state.elsewhere} | {state.spouse or min(lines)} <= lines, (pack.form, pack.tax_year)
        statuses = cross_form._Form(FilingItem(form_key="state", pack=pack, fields={}), {}, {}).statuses
        assert not any(statuses.values())
        if state.apart or state.together or state.partners:
            if {"joint", "separate"} <= set(statuses):
                assert not state.spouse or "columns" in statuses
            else:
                without_boxes.add((pack.form, pack.tax_year))
    assert without_boxes == {("140NR", 2023), ("140PY", 2023)}


def test_a_usual_rule_keeps_its_result_and_its_words():
    """Schedule 1, line 10: 1,000 of other income. Its text is the one that readers of the report know."""
    good = _check(2025, {"f1040": {"8": 1000}, "sched_1": {"10": 1000}}, "f1040", "8 ==")
    assert (good.relation, good.status, good.lhs, good.rhs) == ("8 == sched_1.10", "PASS", 1000, 1000)
    assert good.detail == "1000 == 1000 (whole dollars)"
    bad = _check(2025, {"f1040": {"8": 900}, "sched_1": {"10": 1000}}, "f1040", "8 ==")
    assert bad.status == "FAIL"
    assert bad.detail == ("cross_form rule '8 == sched_1.10' failed on 'f1040': left side = 900, right side = 1000 — the two "
                          "forms disagree; recompute with calc, refill the wrong form, and re-verify")
    absent = _check(2025, {"f1040": {"8": 1000}}, "f1040", "8 ==")
    assert absent.status == "SKIPPED"
    assert absent.detail == ("cross_form rule '8 == sched_1.10' not checked: form_key 'sched_1' is not part of this filing "
                             "(normal when the schedule is not required) — caution: '8' is 1000 (nonzero); if that amount "
                             "flows through 'sched_1', attach that form to the filing and re-verify")


# ---------------------------------------------------------------------------
# A part of the form that stays blank
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("main", ["f1040", "f1040nr"])
@pytest.mark.parametrize("year", YEARS)
def test_form_2441_part_two_stays_blank_when_the_benefits_used_up_the_costs(year, main):
    """One child, income 90,000. Benefits of 5,000: line 27 is 3,000 and line 28 is 5,000, so line 29 is below zero and Part
    II is not filled in. Benefits of 2,000: line 29 is 1,000, line 31 is 1,000, and line 7 is the income."""
    def result(lines):
        return _check(year, {main: _agi(year, 90_000), "f2441": lines}, "f2441", f"7 == {main}.")

    stopped = result({"12": 5000, "27": 3000, "28": 5000})
    assert stopped.status == "SKIPPED" and "Look at line 31" in stopped.detail
    part_two = {"12": 2000, "27": 3000, "28": 2000, "29": 1000, "30": 4000, "31": 1000, "3": 1000, "4": 50_000, "6": 1000}
    assert result({**part_two, "7": 90_000}).status == "PASS"
    assert result({**part_two, "7": 80_000}).status == "FAIL"
    assert result(part_two).status == "FAIL"


@pytest.mark.parametrize("year", YEARS)
def test_schedule_e_with_rentals_alone_ends_on_line_26(year):
    """Rents of 24,000 less costs of 14,000: line 26 is 10,000 and goes straight to Schedule 1, line 5."""
    def result(lines, schedule_1):
        return _check(year, {"sched_1": {"5": schedule_1}, "sched_e": lines}, "sched_e", "41 ==")

    alone = {"24": 10_000, "26": 10_000}
    good = result(alone, 10_000)
    assert good.status == "PASS" and "line 26 in place of line 41" in good.detail
    assert result(alone, 11_000).status == "FAIL"
    assert result(alone, 0).status == "FAIL"
    # With 3,000 from a partnership line 41 is the total, and line 26 alone is not enough.
    partnership = {**alone, "32": 3000, "41": 13_000}
    assert result(partnership, 13_000).status == "PASS"
    assert result(partnership, 10_000).status == "FAIL"
    assert result({**alone, "32": 3000}, 10_000).status == "FAIL"


@pytest.mark.parametrize("year", YEARS)
def test_a_wrong_line_41_is_explained_in_words(year):
    """"Combine lines 26, 32, 37, 39, and 40": 5,000 and 2,000 are 7,000."""
    def result(line_41):
        values = {"26": 5000, "32": 2000, **line_41}
        (check,) = [c for c in verify_relations(_pack("sched_e", year), values) if c.relation.startswith("41 ==")]
        return check

    assert result({"41": 7000}).status == "PASS"
    for wrong in (result({"41": 5000}), result({})):
        assert wrong.status == "FAIL" and "line 41 is the sum of lines 26, 32, 37, 39 and 40; " in wrong.detail


@pytest.mark.parametrize("year", YEARS)
@pytest.mark.parametrize(("line", "theirs", "row"), [("4", "2b", "interest_1.amount"), ("6", "3b", "dividend_1.amount")])
def test_schedule_b_for_a_foreign_account_can_leave_a_small_amount_out(year, line, theirs, row):
    """"You had over $1,500 of taxable interest or ordinary dividends" asks for the part; 900 does not."""
    def result(lines, amount):
        return _check(year, {"f1040": {theirs: amount}, "sched_b": lines}, "sched_b", f"{line} ==")

    assert result({}, 900).status == "SKIPPED"
    assert result({}, 1500).status == "SKIPPED"
    assert result({}, 1501).status == "FAIL"
    assert result({row: 900, line: 900}, 900).status == "PASS"
    assert result({row: 800, line: 800}, 900).status == "FAIL"
    assert result({row: 900}, 900).status == "FAIL"


# ---------------------------------------------------------------------------
# Several copies of a form
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("year", YEARS)
def test_two_schedules_se_are_added(year):
    """Profits of 24,000 and 10,000: 24,000 x 0.9235 x 15.3% = 3,391.09 and 1,412.96, together 4,804.05. The halves are
    1,695.55 and 706.48, together 2,402.03, while the two forms show 1,696 and 707."""
    spouses = {"sched_se": {"12": 3391, "13": 1696}, "sched_se__2": {"12": 1413, "13": 707}}
    for key in spouses:
        tax = _check(year, {**spouses, "sched_2": {"4": 4804}}, key, "12 ==")
        assert (tax.status, tax.lhs, tax.rhs) == ("PASS", 4804, 4804)
        assert _check(year, {**spouses, "sched_2": {"4": 3391}}, key, "12 ==").status == "FAIL"
        half = _check(year, {**spouses, "sched_1": {"15": 2402}}, key, "13 ==")
        assert (half.status, half.lhs, half.rhs) == ("PASS", 2403, 2402) and "rounding" in half.detail
        assert _check(year, {**spouses, "sched_1": {"15": 2401}}, key, "13 ==").status == "FAIL"


@pytest.mark.parametrize("year", (2022, *YEARS))
def test_two_businesses_are_added(year):
    """A profit of 24,000 and a loss of 3,000 are 21,000 on Schedule 1, line 3."""
    both = {"sched_c": {"31": 24_000}, "sched_c__2": {"31": -3000}}
    for key in both:
        assert _check(year, {**both, "sched_1": {"3": 21_000}}, key, "31 ==").status == "PASS"
        assert _check(year, {**both, "sched_1": {"3": 24_000}}, key, "31 ==").status == "FAIL"
    # One business alone is held exactly, without the dollar for rounding.
    assert _check(year, {"sched_c": {"31": 24_000}, "sched_1": {"3": 24_001}}, "sched_c", "31 ==").status == "FAIL"


@pytest.mark.parametrize("year", YEARS)
def test_forms_1116_are_summed_up_on_one_of_them(year):
    """800 for general income and 200 for passive income: Part IV of the first one has 1,000."""
    def results(first, second, credit):
        forms = {"f1116": {"24": 800, **first}, "f1116__2": {"24": 200, **second}, "sched_3": {"1": credit}}
        return [_check(year, forms, key, "35 ==") for key in ("f1116", "f1116__2")]

    summary, attached = results({"35": 1000}, {}, 1000)
    assert summary.status == "PASS"
    assert attached.status == "SKIPPED" and "'f1116' has the total" in attached.detail
    assert [c.status for c in results({"35": 1000}, {}, 800)] == ["FAIL", "SKIPPED"]
    # The copy for the alternative minimum tax has a line 35 of its own.
    summary, minimum_tax = results({"35": 1000}, {"35": 900}, 1000)
    assert summary.status == "PASS"
    assert minimum_tax.status == "SKIPPED" and "900 with Form 6251, line 8" in minimum_tax.detail
    # Part IV on both, and the credit split between them, is wrong on either reading.
    assert [c.status for c in results({"35": 800}, {"35": 200}, 1000)] == ["FAIL", "FAIL"]
    assert _check(year, {"f1116": {"35": 1000}, "sched_3": {"1": 900}}, "f1116", "35 ==").status == "FAIL"


@pytest.mark.parametrize("year", YEARS)
def test_the_credit_of_another_category_is_not_lost(year):
    """1,200 for general income and 300 for passive income, each with a Part IV of its own: the credit is 1,500."""
    general, passive = {"category.general": True, "24": 1200}, {"category.passive": True, "24": 300}

    def results(first, second, credit, *more):
        forms = {"f1116": first, "f1116__2": second, "sched_3": {"1": credit}}
        forms |= {f"f1116__{number}": lines for number, lines in enumerate(more, 3)}
        return [_check(year, forms, key, "35 ==") for key in forms if key != "sched_3"]

    apart = ({**general, "28": 1200, "32": 1200, "35": 1200}, {**passive, "27": 300, "32": 300, "35": 300})
    larger, lost = results(*apart, 1200)
    assert (larger.status, lost.status, lost.lhs, lost.rhs) == ("PASS", "FAIL", 1500, 1200)
    assert "different categories" in lost.detail and "line 27 of 'f1116'" in lost.detail and "6251" not in lost.detail
    # The same two forms with the smaller credit, or with the right credit and no summary.
    assert [c.status for c in results(*apart, 300)] == ["FAIL", "PASS"]
    unsummed = results(*apart, 1500)
    assert [c.status for c in unsummed] == ["FAIL", "FAIL"] and "Part IV belongs on one Form 1116 only" in unsummed[0].detail
    summary = {**general, "27": 300, "28": 1200, "32": 1500, "35": 1500}
    assert [c.status for c in results(summary, passive, 1500)] == ["PASS", "SKIPPED"]
    # Two equal credits do not hide each other.
    equal = ({**general, "28": 1200, "35": 1200}, {**passive, "24": 1200, "27": 1200, "35": 1200})
    assert [c.status for c in results(*equal, 1200)] == ["PASS", "FAIL"]
    # The forms for the alternative minimum tax repeat the categories.
    minimum_tax = ({**general, "24": 1100, "27": 280, "28": 1100, "35": 1380}, {**passive, "24": 280})
    assert [c.status for c in results(summary, passive, 1500, *minimum_tax)] == ["PASS", "SKIPPED", "SKIPPED", "SKIPPED"]
    alone = ({**general, "28": 1200, "35": 1200}, {**general, "28": 1100, "35": 1100})
    assert [c.status for c in results(*alone, 1200)] == ["PASS", "SKIPPED"]


@pytest.mark.parametrize("year", YEARS)
def test_a_second_student_has_page_two_only(year):
    """Two students with 4,000 of costs each: 2 x 2,500 = 5,000, of which 40% (2,000) is refundable and 3,000 is not."""
    first = {"1": 5000, "7": 5000, "8": 2000, "9": 3000, "19": 3000, "30": 2500}
    forms = {"f8863": first, "f8863__2": {"30": 2500}, "f1040": {"29": 2000}, "sched_3": {"3": 3000}}
    for line in ("8 ==", "19 =="):
        assert _check(year, forms, "f8863", line).status == "PASS"
        assert _check(year, forms, "f8863__2", line).status == "SKIPPED"
    wrong = {**forms, "f1040": {"29": 2500}, "sched_3": {"3": 2500}}
    for line in ("8 ==", "19 =="):
        assert _check(year, wrong, "f8863", line).status == "FAIL"
    # One Form 8863 that leaves the total out is not a further copy.
    assert _check(year, {"f8863": {"30": 2500}, "f1040": {"29": 1000}}, "f8863", "8 ==").status == "FAIL"


def test_a_further_schedule_1a_has_part_two_only():
    """Tips from six employers in 2026: the sixth is on a second Schedule 1-A, and the totals are on the first."""
    forms = {"sched_1a": {"1": 60_000, "44": 4000}, "sched_1a__2": {"4a.v": 500}, "f1040": {**_agi(2026, 60_000), "13a": 4000}}
    for line in ("1 == f1040.", "44 == f1040."):
        assert _check(2026, forms, "sched_1a", line).status == "PASS"
        assert _check(2026, forms, "sched_1a__2", line).status == "SKIPPED"
    wrong = {**forms, "f1040": {**_agi(2026, 61_000), "13a": 3500}}
    for line in ("1 == f1040.", "44 == f1040."):
        assert _check(2026, wrong, "sched_1a", line).status == "FAIL"


@pytest.mark.parametrize("year", YEARS)
def test_the_totals_of_several_schedules_e_are_on_one(year):
    """Four properties need two schedules. Only one has lines 23a to 26; two with totals of their own are wrong."""
    forms = {"sched_e": {"26": 10_000}, "sched_e__2": {"22.a": 2000}, "sched_1": {"5": 10_000}}
    assert _check(year, forms, "sched_e", "41 ==").status == "PASS"
    further = _check(year, forms, "sched_e__2", "41 ==")
    assert further.status == "SKIPPED" and "'sched_e' has the totals" in further.detail
    split = {"sched_e": {"26": 6000}, "sched_e__2": {"26": 4000}, "sched_1": {"5": 10_000}}
    assert [_check(year, split, key, "41 ==").status for key in ("sched_e", "sched_e__2")] == ["FAIL", "FAIL"]


# ---------------------------------------------------------------------------
# A year with two residencies
# ---------------------------------------------------------------------------


def _two_parts(year: int, returned: str, labelled: bool) -> dict[str, dict[str, object]]:
    """Wages of 60,000, of which 20,000 in the nonresident part; other income 1,000; 500 of interest on a student loan; a
    credit of 600 for child care and 50 of foreign tax; child tax credit 2,000; other taxes 300. All of it belongs to the
    return, and the other form shows the wages of its part."""
    statement = {"f1040": "f1040nr", "f1040nr": "f1040"}[returned]
    taxes = "23" if returned == "f1040" else "23b"
    label = ({key: {"special_processing.other": True, "special_processing.other_text": LABELS[role]}
              for key, role in ((returned, "return"), (statement, "statement"))}
             if labelled else {returned: {}, statement: {}})
    return {
        returned: {"1a": 60_000, "1z": 60_000, "8": 1000, "9": 61_000, "10": 500, **_agi(year, 60_500), "19": 2000,
                   "20": 650, taxes: 300, "24a" if year == 2026 else "24": 5000, **label[returned]},
        statement: {"1a": 20_000, "1z": 20_000, "9": 20_000, **_agi(year, 20_000), **label[statement]},
        "sched_1": {"10": 1000, "26": 500}, "sched_2": {"21": 300}, "sched_3": {"1": 50, "2": 600, "8": 650},
        "sched_8812": {"1": 60_500, "14": 2000}, "f2441": {"7": 60_500, "11": 600},
    }


@pytest.mark.parametrize(("year", "labelled"), [(2023, False), (2024, False), (2025, True), (2025, False), (2026, True)])
@pytest.mark.parametrize("returned", ["f1040", "f1040nr"])
def test_the_schedules_go_with_the_return_and_not_with_its_statement(year, labelled, returned):
    forms = _two_parts(year, returned, labelled)

    def failures(changed):
        items = [_item(year, key, lines) for key, lines in changed.items()]
        return {(c.form_key, c.relation.partition(" ==")[0]) for c in _checks(items)
                if c.status == "FAIL" and "dual-status" not in c.relation}

    assert failures(forms) == set()
    statement = {"f1040": "f1040nr", "f1040nr": "f1040"}[returned]
    skipped = _check(year, forms, statement, "8 == sched_1.10")
    assert skipped.status == "SKIPPED" and "statement for a part of the year" in skipped.detail
    # A wrong amount on the return, or on a schedule, is found as before.
    wrong = {**forms, returned: {**forms[returned], "8": 1100}}
    assert (returned, "8") in failures(wrong)
    wrong = {**forms, "f2441": {**forms["f2441"], "7": 61_000}}
    assert ("f2441", "7") in failures(wrong)
    wrong = {**forms, "sched_2": {"21": 400}}
    assert (returned, "23" if returned == "f1040" else "23b") in failures(wrong)


@pytest.mark.parametrize("year", YEARS)
def test_the_nonresident_tax_can_be_left_off_the_statement(year):
    """300 of tax on dividends of the nonresident part. On the statement line 23a may be blank; on a nonresident's own return it
    may not, and a different amount is wrong everywhere."""
    forms = {**_two_parts(year, "f1040", year >= 2025), "sched_nec": {"15": 300}}
    start = "15 == f1040nr."
    left_out = _check(year, forms, "sched_nec", start)
    assert left_out.status == "SKIPPED" and "Look for the 300 on the return" in left_out.detail
    with_tax = {**forms, "f1040nr": {**forms["f1040nr"], "23a": 300}}
    assert _check(year, with_tax, "sched_nec", start).status == "PASS"
    assert _check(year, {**forms, "f1040nr": {**forms["f1040nr"], "23a": 200}}, "sched_nec", start).status == "FAIL"
    assert _check(year, {"f1040nr": _agi(year, 20_000), "sched_nec": {"15": 300}}, "sched_nec", start).status == "FAIL"
    departure = {**_two_parts(year, "f1040nr", year >= 2025), "sched_nec": {"15": 300}}
    assert _check(year, departure, "sched_nec", start).status == "FAIL"


@pytest.mark.parametrize("year", YEARS)
def test_the_return_of_a_departure_year_deducts_what_belongs_to_both_parts(year):
    """State tax of 1,200 in the nonresident part and 3,000 in the resident part: line 12 of the return is 4,200."""
    total, line = ("9", "12a") if year == 2026 else ("8", "12")
    resident_line, sum_line = ("12e" if year >= 2025 else "12"), ("18" if year == 2026 else "17")

    def result(deduction, resident=0, schedule_a=0):
        forms = _two_parts(year, "f1040nr", year >= 2025)
        forms["f1040nr"][line] = deduction
        forms["f1040"][resident_line] = resident
        forms["sched_a_nr"] = {"1a": 1200, "1b": 1200, total: 1200}
        if schedule_a:
            forms["sched_a"] = {"5a": schedule_a, "5e": schedule_a, sum_line: schedule_a}
        return _check(year, forms, "sched_a_nr", f"{total} ==")

    assert result(1200).status == "PASS"
    assert result(4200, resident=3000).status == "PASS"
    assert result(4200, schedule_a=3000).status == "PASS"
    unknown = result(4200)
    assert unknown.status == "SKIPPED" and "They have to be 3000" in unknown.detail
    assert result(4000, resident=3000).status == "FAIL"
    assert result(4000, schedule_a=3000).status == "FAIL"
    assert result(1000).status == "FAIL"
    # A nonresident for the whole year has no second part.
    alone = {"f1040nr": {line: 4200}, "sched_a_nr": {"1a": 1200, "1b": 1200, total: 1200}}
    assert _check(year, alone, "sched_a_nr", f"{total} ==").status == "FAIL"


@pytest.mark.parametrize("year", YEARS)
def test_the_statement_can_leave_the_nonresident_deductions_to_the_return(year):
    total, line = ("9", "12a") if year == 2026 else ("8", "12")
    forms = {**_two_parts(year, "f1040", year >= 2025), "sched_a_nr": {"1a": 1200, "1b": 1200, total: 1200}}
    assert _check(year, forms, "sched_a_nr", f"{total} ==").status == "SKIPPED"
    forms["f1040nr"][line] = 1200
    assert _check(year, forms, "sched_a_nr", f"{total} ==").status == "PASS"
    if year >= 2025:  # the label says that this is the statement
        forms["f1040nr"][line] = 1500
        assert _check(year, forms, "sched_a_nr", f"{total} ==").status == "FAIL"


@pytest.mark.parametrize("year", YEARS)
@pytest.mark.parametrize(("line", "theirs"), [("4", "2b"), ("6", "3b")])
def test_schedule_b_in_a_departure_year(year, line, theirs):
    """The return is Form 1040-NR (Pub. 519 (2025), chapter 6), and it has the 1,900 of interest or dividends."""
    def result(amount):
        forms = _two_parts(year, "f1040nr", year >= 2025)
        forms["f1040nr"][theirs] = 1900
        return _check(year, {**forms, "sched_b": {line: amount}}, "sched_b", f"{line} ==")

    if year >= 2025:  # without the labels the statement is not known, and a blank line there is a difference
        assert result(1900).status == "PASS" and "'f1040nr'" in result(1900).detail
        wrong = result(190)
        assert wrong.status == "SKIPPED" and f"line {theirs} of Form 1040-NR yourself (190 and 1900)" in wrong.detail
    else:
        assert (result(1900).status, result(190).status) == ("SKIPPED", "FAIL")


@pytest.mark.parametrize("year", YEARS)
def test_interest_that_a_treaty_exempts_with_tax_withheld_goes_on_schedule_nec(year):
    """5,000 of pay and 300 of interest are exempt by treaty, and the bank withheld tax from the interest: item L has 5,300,
    line 1k 5,000, and Schedule NEC, line 2c, the 300 at 0% (Instructions for Form 1040-NR (2025), line 2b, Exception 2)."""
    def result(line_1k, item_l, nec):
        forms = {"f1040nr": {"1k": line_1k}, "sched_oi": {"1e": item_l}}
        return _check(year, forms | ({"sched_nec": nec} if nec else {}), "f1040nr", "1k ==")

    for column, rate in (("d", "0"), ("d", "0%"), ("e", "0.0")):
        right = result(5000, 5300, {f"{column}.rate": rate, f"2c.{column}": 300})
        assert right.status == "SKIPPED" and "300 at 0% (line 2c." in right.detail and "only if tax was withheld" in right.detail
    assert result(5300, 5300, {"d.rate": "0", "2c.d": 300}).status == "PASS"
    assert result(5000, 5000, {"d.rate": "0", "2c.d": 300}).status == "PASS"
    # Interest at 10% is not exempt, another amount is another difference, and line 1k is never the larger one.
    assert result(5000, 5300, {"d.rate": "10", "2c.d": 300}).status == "FAIL"
    assert result(5000, 5300, {"2c.d": 300}).status == "FAIL"
    assert result(5000, 5400, {"d.rate": "0", "2c.d": 300}).status == "FAIL"
    assert result(5300, 5000, {"d.rate": "0", "2c.d": 300}).status == "FAIL"
    assert result(5000, 5300, None).status == "FAIL"


@pytest.mark.parametrize("year", YEARS)
def test_other_income_that_a_treaty_exempts_goes_on_schedule_nec_too(year):
    """Instructions for Form 1040-NR (2025), Schedule NEC, line 11: "If your gambling winnings are exempt by treaty, enter all gambling
    winnings on line 11, column (d), specifying 0%"; for the whole schedule: "Use column (d) if the income is subject to a 0% rate"."""
    def result(nec, item_l=5300):
        return _check(year, {"f1040nr": {"1k": 5000}, "sched_oi": {"1e": item_l}, "sched_nec": nec}, "f1040nr", "1k ==")

    for line in ("11d", "5d", "7d", "1a.d", "12d"):
        right = result({"d.rate": "0", line: 300})
        assert right.status == "SKIPPED" and f"line {line}: 300" in right.detail and "tax was withheld" not in right.detail
        # Line 1k: "all your income that is exempt from tax by an income tax treaty, including both effectively connected income and not
        # effectively connected income". Only gambling winnings and interest have a sentence that sends them to the schedule.
        assert (f"Check line {line}:" in right.detail) == (line != "11d") and "That is right" not in right.detail
        assert ("Gambling winnings that a treaty exempts go there" in right.detail) == (line == "11d")
    assert result({"d.rate": "0%", "2c.d": 100, "11d": 200}).status == "SKIPPED"
    assert result({"d.rate": "15", "e.rate": "0", "7d": 900, "7e": 300}).status == "SKIPPED"
    # Interest that the law itself exempts can stand beside it, at 0% and not in item L.
    beside = result({"d.rate": "0", "2c.d": 40, "11d": 300})
    assert beside.status == "SKIPPED" and "line 2c.d" not in beside.detail
    # The totals are no income of their own, and another amount explains nothing.
    assert result({"d.rate": "0", "13d": 300, "14d": 300}).status == "FAIL"
    assert result({"d.rate": "0", "2c.d": 100, "11d": 100}).status == "FAIL"
    assert result({"d.rate": "10", "11d": 300}).status == "FAIL"


def test_which_relations_mix_the_return_with_its_statement():
    """Used on packets too: a schedule belongs to the return; what only a nonresident files goes with either form."""
    arrival, departure = {"f1040nr"}, {"f1040"}
    assert of_two_returns("7 == f1040nr.11a", "f2441", arrival)
    assert not of_two_returns("7 == f1040.11a", "f2441", arrival)
    assert of_two_returns("8 == sched_1.10", "f1040nr", arrival)
    assert not of_two_returns("8 == sched_1.10", "f1040", arrival)
    assert not of_two_returns("1k == sched_oi.1e", "f1040nr", arrival)
    assert not of_two_returns("15 == f1040nr.23a", "sched_nec", arrival)
    assert of_two_returns("13 == f1040.11a", "ca540nr", departure)
    assert not of_two_returns("13 == f1040.11a", "ca540nr", set())


# ---------------------------------------------------------------------------
# Itemized deductions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("year", "status", "paid", "right", "wrong"), [
    # "Enter the smaller of line 1a or $10,000 ($5,000 if married filing separately)"
    (2023, "single", 12_000, 10_000, 5000),
    (2023, "married_filing_separately", 12_000, 5000, 10_000),
    (2024, "married_filing_separately", 4000, 4000, 5000),
    (2024, "single", 4000, 4000, 3000),
    # "Enter the smaller of line 1a or $40,000 ($20,000 if married filing separately)"
    (2025, "single", 41_000, 40_000, 41_000),
    (2025, "married_filing_separately", 30_000, 20_000, 30_000),
    # Draft: "Enter the smaller of line 1a or $40,400 ($20,200 if married filing separately)"
    (2026, "qualifying_surviving_spouse", 50_000, 40_400, 40_000),
    (2026, "married_filing_separately", 50_000, 20_200, 40_400),
])
def test_the_limit_on_state_taxes_of_a_nonresident(year, status, paid, right, wrong):
    def result(taken):
        forms = {"f1040nr": {f"filing_status.{status}": True, **_agi(year, 90_000)}, "sched_a_nr": {"1a": paid, "1b": taken}}
        return _check(year, forms, "sched_a_nr", "sched_a_nr.1b ==")

    assert (result(right).status, result(right).rhs) == ("PASS", right)
    assert (result(wrong).status, result(wrong).rhs) == ("FAIL", right)
    assert result(0).status == "FAIL"


@pytest.mark.parametrize(("year", "status", "income", "limit", "floor"), [
    # 560,000 is 60,000 over 500,000: 40,000 - 30% x 60,000 = 22,000. Separately: (40,000 - 30% x 30,000) / 2 = 15,500.
    (2025, "single", 560_000, 22_000, 10_000),
    (2025, "married_filing_separately", 280_000, 15_500, 5000),
    # 605,000 is 100,000 over 505,000: 40,400 - 30,000 = 10,400.
    (2026, "single", 605_000, 10_400, 10_000),
])
def test_the_limit_on_state_taxes_goes_down_with_a_high_income(year, status, income, limit, floor):
    def result(taken):
        forms = {"f1040nr": {f"filing_status.{status}": True, **_agi(year, income)},
                 "sched_a_nr": {"1a": 60_000, "1b": taken}}
        return _check(year, forms, "sched_a_nr", "sched_a_nr.1b ==")

    assert result(limit).status == "PASS"
    assert result(limit + 1).status == "FAIL"
    # The modified adjusted gross income can be higher than line 11b, but the limit has a floor.
    lower = result(floor)
    assert lower.status == "SKIPPED" and "modified" in lower.detail
    assert result(floor - 1).status == "FAIL"


@pytest.mark.parametrize("year", YEARS)
def test_the_limit_on_state_taxes_without_a_filing_status(year):
    whole, half = {2023: (10_000, 5000), 2024: (10_000, 5000), 2025: (40_000, 20_000), 2026: (40_400, 20_200)}[year]

    def result(paid, taken):
        return _check(year, {"sched_a_nr": {"1a": paid, "1b": taken}}, "sched_a_nr", "sched_a_nr.1b ==").status

    assert result(60_000, whole) == result(60_000, half) == "SKIPPED"
    assert result(60_000, whole + 1) == result(60_000, half + 1) == "FAIL"
    assert (result(4000, 4000), result(4000, 3000)) == ("PASS", "FAIL")


@pytest.mark.parametrize(("year", "limit"), [(2023, 10_000), (2024, 10_000), (2025, 40_000), (2026, 40_400)])
def test_the_schedule_alone_only_knows_the_largest_limit_on_state_taxes(year, limit):
    """A married person who files a separate return may take half of it, and the schedule does not say who that is."""
    pack = _pack("sched_a_nr", year)

    def result(paid, taken):
        (check,) = [c for c in verify_relations(pack, {"1a": paid, "1b": taken}) if c.relation.startswith("1b ==")]
        return check.status

    assert result(60_000, limit) == result(60_000, limit // 2) == result(4000, 4000) == "PASS"
    assert result(60_000, limit + 1) == result(4000, 5000) == "FAIL"


def test_one_limit_on_state_taxes_for_both_parts_of_the_year():
    """9,000 of state tax in each part of 2023: the limit of 10,000 is used up by both schedules together."""
    forms = {**_two_parts(2023, "f1040", False), "sched_a_nr": {"1a": 9000, "1b": 4000}}
    forms["f1040nr"]["filing_status.single"] = True
    assert _check(2023, forms, "sched_a_nr", "sched_a_nr.1b ==").status == "SKIPPED"
    assert _check(2023, {**forms, "sched_a_nr": {"1a": 9000, "1b": 9500}}, "sched_a_nr", "sched_a_nr.1b ==").status == "FAIL"


@pytest.mark.parametrize("year", YEARS)
def test_schedule_a_beside_form_1040(year):
    """Income 80,000, medical costs 10,000: 10,000 - 7.5% x 80,000 = 4,000, and 13,000 of mortgage interest: 17,000."""
    total, deduction = ("18" if year == 2026 else "17"), ("12e" if year >= 2025 else "12")

    def result(schedule, line_12, start):
        forms = {"f1040": {**_agi(year, 80_000), deduction: line_12}, "sched_a": schedule}
        return _check(year, forms, "sched_a", f"sched_a.{start} ==")

    schedule = {"1": 10_000, "2": 80_000, "3": 6000, "4": 4000, total: 17_000}
    assert result(schedule, 17_000, "2").status == result(schedule, 17_000, total).status == "PASS"
    assert result({**schedule, "2": 70_000}, 17_000, "2").status == "FAIL"
    assert result({**schedule, "2": 0}, 17_000, "2").status == "FAIL"
    # The standard deduction, with the schedule attached for California: right, but nothing the forms can prove.
    note = result(schedule, 15_750, total)
    assert note.status == "SKIPPED" and "standard deduction" in note.detail and "17000" in note.detail and "15750" in note.detail


@pytest.mark.parametrize(("year", "status", "standard"), [
    (2023, "single", 13_850), (2024, "mfj", 29_200), (2025, "single", 15_750), (2025, "hoh", 23_625), (2025, "qss", 31_500),
    (2025, "mfs", 15_750), (2026, "single", 16_100),
])
def test_a_deduction_below_the_standard_one_has_to_be_schedule_a(year, status, standard):
    """Schedule A has 35,000 and Form 1040 2,500, a slip of the pen: nobody with this status has so small a standard deduction."""
    total, line = ("18" if year == 2026 else "17"), ("12e" if year >= 2025 else "12")

    def result(deduction, **boxes):
        forms = {"f1040": {f"filing_status.{status}": True, line: deduction, **boxes}, "sched_a": {"11": 35_000, total: 35_000}}
        return _check(year, forms, "sched_a", f"sched_a.{total} ==").status

    assert (result(35_000), result(2500), result(0), result(standard - 1), result(standard)) == (
        "PASS", "FAIL", "FAIL", "FAIL", "SKIPPED")
    boxes = (["12a.you_dependent", "12a.spouse_dependent", "12b", "12c"] if year >= 2025 else [
        f"standard_deduction.{box}" for box in ("you_dependent", "spouse_dependent", "spouse_itemizes_or_dual_status")])
    assert [result(2500, **{box: True}) for box in boxes] == ["SKIPPED"] * len(boxes)


def test_schedule_a_leaves_line_2_blank_without_medical_expenses():
    forms = {"f1040": {**_agi(2025, 80_000), "12e": 21_000}, "sched_a": {"5a": 8000, "5e": 8000, "17": 21_000}}
    relations = [c.relation for c in _checks([_item(2025, k, v) for k, v in forms.items()]) if c.form_key == "sched_a"]
    assert relations == ["sched_a.17 == f1040.12e"]
    assert not [c for c in _checks([_item(2025, "f1040", _agi(2025, 80_000)), _item(2025, "sched_a", {})]) if c.form_key == "sched_a"]


@pytest.mark.parametrize("year", YEARS)
def test_schedule_a_in_a_year_with_two_residencies(year):
    """The return is Form 1040: 3,000 of the resident part and 1,200 of the nonresident part are its deduction."""
    total, nonresident, deduction = ("18", "9", "12e") if year == 2026 else ("17", "8", "12e" if year == 2025 else "12")
    forms = {**_two_parts(year, "f1040", year >= 2025), "sched_a": {"5a": 3000, "5e": 3000, total: 3000},
             "sched_a_nr": {"1a": 1200, "1b": 1200, nonresident: 1200}}
    forms["f1040"][deduction] = 4200
    assert _check(year, forms, "sched_a", f"sched_a.{total} ==").status == "PASS"
    forms["f1040"][deduction] = 4000
    assert _check(year, forms, "sched_a", f"sched_a.{total} ==").status == "SKIPPED"


def test_schedule_a_without_form_1040_says_what_to_compare():
    alone = _check(2025, {"sched_a": {"1": 9000, "2": 80_000, "17": 17_000}}, "sched_a", "sched_a.17 ==")
    assert alone.status == "SKIPPED" and "Compare line 2" in alone.detail


# ---------------------------------------------------------------------------
# Which form a rule means
# ---------------------------------------------------------------------------


def test_a_nonresident_is_not_told_to_attach_a_form_1040():
    """Only one of the two main forms belongs to a filing, and the rules for the other one say so."""
    forms = {"f1040nr": {**_agi(2025, 90_000), "2b": 1800}, "f2441": {"3": 3000, "7": 90_000}, "sched_b": {"4": 1700}}
    for key, start in (("f2441", "7 == f1040."), ("sched_b", "4 == f1040.")):
        check = _check(2025, forms, key, start)
        assert check.status == "SKIPPED" and "which has Form 1040-NR ('f1040nr')" in check.detail
        assert "attach" not in check.detail
    assert _check(2025, forms, "f2441", "7 == f1040nr.").status == "PASS"
    assert "compare line 4 with line 2b of Form 1040-NR yourself (1700 and 1800)" in _check(2025, forms, "sched_b", "4 ==").detail
    assert _check(2025, {**forms, "sched_b": {"4": 1800}}, "sched_b", "4 ==").status == "PASS"
    # Line 29 of Form 1040-NR is not the credit for students, so it is not offered.
    student = _check(2025, {"f1040nr": {}, "f8863": {"8": 1000}}, "f8863", "8 ==")
    assert "yourself" not in student.detail
    # Without any main form the advice stays.
    assert "attach that form" in _check(2025, {"f2441": {"3": 3000, "7": 90_000}}, "f2441", "7 == f1040.").detail


def test_the_returns_of_two_years_are_held_apart():
    """2024 with 300 on Schedule 2 and 2025 with 700, in one filing: each return goes with the schedule of its year."""
    def results(older):
        items = [_item(2025, "f1040", {"23": 700}), _item(2025, "sched_2", {"21": 700}),
                 _item(2024, "f1040", {"23": older}).model_copy(update={"form_key": "f1040_2024"}),
                 _item(2024, "sched_2", {"21": 300}).model_copy(update={"form_key": "sched_2_2024"})]
        return {c.form_key: c for c in _checks(items) if c.relation == "23 == sched_2.21"}

    right = results(300)
    assert [right[key].status for key in ("f1040", "f1040_2024")] == ["PASS", "PASS"]
    assert right["f1040_2024"].detail == "300 == 300 (sched_2_2024.21) (whole dollars)"
    assert results(700)["f1040_2024"].status == "FAIL"


def test_a_schedule_of_another_year_is_no_match():
    items = [_item(2025, "f1040", {"23": 700}), _item(2024, "sched_2", {"21": 700})]
    (check,) = [c for c in _checks(items) if c.relation == "23 == sched_2.21"]
    assert check.status == "SKIPPED" and "'sched_2' is for 2024, and 'f1040' for 2025" in check.detail


def test_two_forms_that_a_rule_can_mean_are_not_guessed():
    items = [_item(2025, "f1040", {"23": 700}), _item(2025, "sched_2__a", {"21": 700}), _item(2025, "sched_2__b", {"21": 300})]
    (check,) = [c for c in _checks(items) if c.relation == "23 == sched_2.21"]
    assert check.status == "SKIPPED" and "give the one that belongs to 'f1040' the form_key 'sched_2'" in check.detail


def _two_persons(year: int, first: str = "", second: str = "_2", status: str = "separate") -> dict[str, tuple[str, dict[str, object]]]:
    """Two spouses with a federal return each. One has a business with 5,000 and an income of 60,000, the other one a business
    with 9,000 and an income of 40,000. The keys end as given."""
    def one(ending, profit, income):
        return {f"f1040{ending}": ("f1040", {**FEDERAL[status], "8": profit, **_agi(year, income)}),
                f"sched_1{ending}": ("sched_1", {"3": profit, "10": profit}), f"sched_c{ending}": ("sched_c", {"31": profit})}

    return one(first, 5000, 60_000) | one(second, 9000, 40_000)


def _by_key(year: int, forms: dict[str, tuple[str, dict[str, object]]], *more: FilingItem) -> dict[tuple[str, str], object]:
    items = [_item(year, form, lines).model_copy(update={"form_key": key}) for key, (form, lines) in forms.items()]
    return {(c.form_key, c.relation): c for c in _checks([*items, *more])}


@pytest.mark.parametrize("year", YEARS)
@pytest.mark.parametrize("endings", [("", "_2"), ("_a", "_b")])
def test_two_federal_returns_of_one_year_keep_their_schedules(year, endings):
    """Each Schedule C goes with the Schedule 1 of its own person (line 31: "include on Schedule 1 (Form 1040), line 3")."""
    forms = _two_persons(year, *endings)
    rules = [(f"{key}{ending}", rule) for ending in endings for key, rule in (("f1040", "8 == sched_1.10"), ("sched_c", "31 == sched_1.3"))]
    right = _by_key(year, forms)
    assert [right[rule].status for rule in rules] == ["PASS"] * 4
    wrong = {**forms, f"sched_1{endings[1]}": ("sched_1", {"3": 8000, "10": 9000})}
    assert [_by_key(year, wrong)[rule].status for rule in rules] == ["PASS", "PASS", "PASS", "FAIL"]
    # Everything on the Schedule 1 of one person is wrong as well.
    wrong = {**forms, f"sched_1{endings[0]}": ("sched_1", {"3": 14_000, "10": 14_000})}
    assert [_by_key(year, wrong)[rule].status for rule in rules] == ["FAIL", "FAIL", "PASS", "PASS"]


def test_a_second_business_can_have_the_ending_of_the_other_return():
    """One person has two businesses (3,000 and 2,000), the other one has one (9,000). 'sched_c_2' then tells nothing."""
    forms = _two_persons(2025) | {"sched_c": ("sched_c", {"31": 3000}), "sched_c_2": ("sched_c", {"31": 2000}),
                                  "sched_c_3": ("sched_c", {"31": 9000})}
    found = _by_key(2025, forms)
    for key in ("sched_c", "sched_c_2", "sched_c_3"):
        check = found[key, "31 == sched_1.3"]
        assert check.status == "SKIPPED" and "Verify each federal return in a call of its own" in check.detail
    # No way to share them out gives 5,000 and 9,000.
    forms["sched_c_2"] = ("sched_c", {"31": 1000})
    assert _by_key(2025, forms)["sched_c", "31 == sched_1.3"].status == "FAIL"


def test_the_schedule_a_of_one_of_two_persons():
    """16,000 is the deduction of the second person; the key does not have to say so."""
    forms = _two_persons(2025)
    forms["f1040_2"][1]["12e"] = 16_000
    found = _by_key(2025, {**forms, "sched_a": ("sched_a", {"5a": 16_000, "5e": 16_000, "17": 16_000})})
    assert found["sched_a", "sched_a.17 == f1040_2.12e"].status == "PASS"


@pytest.mark.parametrize("year", (2024, 2025))
def test_two_federal_returns_have_a_schedule_d_each(year):
    """A gain of 700 on one return and of 900 on the other. Two Schedules D belong to one return never, and to two always."""
    line = "7a" if year >= 2025 else "7"
    forms = _two_persons(year)
    for ending, gain in (("", 700), ("_2", 900)):
        forms[f"f1040{ending}"][1][line] = gain
        forms[f"sched_d{ending}"] = ("sched_d", {"16": gain})
    assert not [c for c in _by_key(year, forms).values() if c.status == "FAIL"]
    forms["sched_d_2"] = ("sched_d", {"16": 800})
    unsure = [c for c in _by_key(year, forms).values() if "Read as one return" in c.detail]
    assert [c.status for c in unsure] == ["SKIPPED"]
    both_on_one = [_item(year, "f1040", {line: 700}), _item(year, "sched_d", {"16": 700}), _item(year, "sched_d__2", {"16": 900})]
    assert [c.status for c in _checks(both_on_one) if c.relation == "one Schedule D per return"] == ["FAIL"]


def test_the_returns_of_two_years_have_a_schedule_d_each():
    items = [_item(year, form, lines).model_copy(update={"form_key": f"{form}{ending}"})
             for year, ending, line, gain in ((2025, "", "7a", 700), (2024, "_2024", "7", 900))
             for form, lines in (("f1040", {line: gain}), ("sched_d", {"16": gain}))]
    assert not [c for c in _checks(items) if c.status == "FAIL"]
    items[-1] = _item(2024, "sched_d", {"16": 800}).model_copy(update={"form_key": "sched_d_2024"})
    assert len([c for c in _checks(items) if c.status == "FAIL"]) == 1


# ---------------------------------------------------------------------------
# The federal income on a state's form
# ---------------------------------------------------------------------------

THREE = (2023, 2024, 2025)
# The form, its years, the line with the federal income, and what the return of a couple and the return of one spouse say.
COUPLES: dict[str, tuple[str, tuple[int, ...], str, dict[str, object], dict[str, object]]] = {
    "az140": ("az", YEARS, "12", {"4_filing_status::mfj": True}, {"6_filing_status::mfs": True}),
    "form540": ("ca", THREE, "13", {"filing_status.mfj": True}, {"filing_status.mfs": True}),
    "form540nr": ("ca", THREE, "13", {"filing_status.mfj": True}, {"filing_status.mfs": True}),
    "d40": ("dc", THREE, "4", {"filing_status.married_filing_jointly": True}, {"filing_status.married_filing_separately": True}),
    "pit_res": ("de", THREE, "1b", {"filing_status.joint": True}, {"filing_status.married_filing_separate": True}),
    "ga500": ("ga", THREE, "8", {"5": "B"}, {"5": "C"}),
    "il1040": ("il", THREE, "1", {"A_filing_status::mfj": True}, {"A_filing_status::mfs": True}),
    "form740": ("ky", THREE, "5_b", {"filing_status.married_filing_joint": True},
                {"filing_status.married_filing_separate_returns": True}),
    "form1": ("ma", (2023, 2025), "b", {"1_filing_status::mfj": True}, {"1_filing_status::mfs": True}),
    "md502": ("md", THREE, "1", {"filing_status_2_mfj": True}, {"filing_status_3_mfs": True}),
    "f1040me": ("me", THREE, "14", {"filing_status.married_filing_jointly": True}, {"filing_status.single": True}),
    "d400": ("nc", THREE, "6", {"filing_status::mfj": True}, {"filing_status::mfs": True}),
    "f1040n": ("ne", THREE, "5", {"filing_status.married_filing_jointly": True}, {"filing_status.married_filing_separately": True}),
    "it201": ("ny", THREE, "19", {"A_filing_status::mfj": True}, {"A_filing_status::mfs": True}),
    "it203": ("ny", THREE, "19_federal_agi_fed", {"A_filing_status_mfj": True}, {"A_filing_status_mfs": True}),
    "form511": ("ok", THREE, "1", {"filing_status.married_filing_joint": True}, {"filing_status.married_filing_separate": True}),
    "or40": ("or", THREE, "7", {"filing_status.married_filing_jointly": True},
             {"filing_status.married_filing_separately": True, "calculated_as_if_federal.yes": True}),
    "ri1040": ("ri", THREE, "1", {"filing_status.married_filing_jointly": True},
               {"filing_status.married_filing_separately": True}),
    "tc40": ("ut", THREE, "4", {"1": "2"}, {"1": "9"}),
    "va760": ("va", YEARS, "1", {"filing_status_code": "2"}, {"filing_status_code": "3"}),
    "in111": ("vt", THREE, "1", {"filing_status.married_filing_jointly": True},
              {"filing_status.married_filing_separately": True, "recomputed.yes": True}),
    "wi_form1": ("wi", THREE, "1", {"filing_status::married_filing_joint": True}, {"filing_status::married_filing_separate": True}),
    "it140": ("wv", (2023, 2024), "1", {"filing_status.married_filing_joint": True},
              {"filing_status.married_filing_separate": True}),
}
FEDERAL = {"joint": {"filing_status.mfj": True}, "separate": {"filing_status.mfs": True}, "single": {"filing_status.single": True},
           "head": {"filing_status.hoh": True}}


# Arizona: "You may file a separate return, even if you and your spouse filed a joint federal return." Delaware: "whichever they
# elect". The others say the same in their own words.
FREE_CHOICE = ("az", "dc", "de", "ky", "va", "wi", "wv")


def _state(year: int, state: str, form: str, lines: dict[str, object], federal: dict[str, object], line: str, main: str = "f1040"):
    """The check of one line of a state's form, beside one federal return."""
    items = [_item(year, form, lines, f"states/{state}"), _item(year, main, federal)]
    (found,) = [c for c in _checks(items) if c.form_key == form and c.relation.startswith(f"{line} == f1040.")]
    return found


@pytest.mark.parametrize(("form", "year"), [(form, year) for form, (_, years, *_) in COUPLES.items() for year in years])
def test_one_of_two_spouses_with_a_joint_federal_return(form, year):
    """Together the couple has 100,000 and files jointly with the IRS. One of them has 60,000 and files alone in the state."""
    state, _, line, joint, alone = COUPLES[form]

    def result(boxes, amount, federal, income=100_000):
        return _state(year, state, form, {**boxes, line: amount}, {**FEDERAL[federal], **_agi(year, income)}, line)

    apart = result(alone, 60_000, "joint")
    assert apart.status == "SKIPPED" and f"ine {line} " in apart.detail
    if state in FREE_CHOICE or (state, year) == ("ma", 2023):
        assert "only if" not in apart.detail
    else:
        assert "takes a separate one only if" in apart.detail and "file jointly there too" in apart.detail
    # The same status on both returns: the amounts have to agree.
    assert result(joint, 100_000, "joint").status == "PASS"
    assert result(joint, 60_000, "joint").status == "FAIL"
    if state not in ("or", "ut", "vt"):  # their boxes ask for a federal return that is not in the filing
        assert result(alone, 60_000, "separate", 60_000).status == "PASS"
        assert result(alone, 100_000, "separate", 60_000).status == "FAIL"


def test_a_state_form_without_a_filing_status_is_told_to_tick_it_first():
    """60,000 is right for one of two spouses, and wrong for both. Only the filing status tells which."""
    def result(amount, federal, **boxes):
        return _state(2025, "md", "md502", {**boxes, "1": amount}, {**FEDERAL[federal], **_agi(2025, 100_000)}, "1")

    unknown = result(60_000, "joint")
    assert unknown.status == "FAIL" and "tick the status and verify again before you change an amount" in unknown.detail
    assert result(100_000, "joint").status == "PASS"
    # A person who files alone everywhere, and a couple that files jointly everywhere, get the usual words.
    for check in (result(60_000, "single"), result(60_000, "joint", filing_status_2_mfj=True)):
        assert check.status == "FAIL" and check.detail.endswith("recompute with calc, refill the wrong form, and re-verify")


@pytest.mark.parametrize("year", THREE)
@pytest.mark.parametrize(("form", "unmarked", "wanted"), [
    ("or40", {"filing_status.married_filing_separately": True}, "the box 'calculated_as_if_federal.yes'"),
    ("tc40", {"1": "3"}, "'9' on line 1"),
    ("in111", {"filing_status.married_filing_separately": True}, "the box 'recomputed.yes'"),
])
def test_a_state_that_wants_the_recomputed_federal_return_marked(form, unmarked, wanted, year):
    """Without the mark the return is not right, and the message says what is missing, not that the joint income goes there."""
    state, _, line, *_ = COUPLES[form]
    check = _state(year, state, form, {**unmarked, line: 60_000}, {**FEDERAL["joint"], **_agi(year, 100_000)}, line)
    assert check.status == "FAIL"
    assert "is a joint return, and this one is for one person" in check.detail and check.detail.endswith(f"say so with {wanted}")
    assert "takes a separate one only if" in check.detail


def test_massachusetts_wants_a_joint_return_after_a_joint_federal_one():
    """M.G.L. c. 62C, § 6(a)(2), from 2024. A couple with 60,000 and 40,000 of income there has to file jointly."""
    def detail(year):
        return _state(year, "ma", "form1", {"1_filing_status::mfs": True, "b": 60_000},
                      {**FEDERAL["joint"], **_agi(year, 100_000)}, "b").detail

    assert "only if one of you had no more than $8,000 of Massachusetts income" in detail(2025)
    assert "$8,000" not in detail(2023)
    assert set(cross_form._APART_ONLY_IF) == {f"states/{state}" for state in (
        "ca", "ga", "il", "ma", "md", "me", "nc", "ne", "ny", "ok", "or", "ri", "ut", "vt")}
    assert all(cross_form._STATES[state].apart for state in cross_form._APART_ONLY_IF)


@pytest.mark.parametrize(("form", "federal"), [
    ("az140", "separate"), ("d40", "separate"), ("form740", "separate"), ("wi_form1", "separate"),
    ("form540", "single"), ("form540nr", "head"), ("d40", "single"),
])
@pytest.mark.parametrize("year", THREE)
def test_one_state_return_for_two_federal_returns(form, federal, year):
    """Two persons with 60,000 and 40,000 have a federal return each and one state return with 100,000."""
    state, _, line, joint, _ = COUPLES[form]
    check = _state(year, state, form, {**joint, line: 100_000}, {**FEDERAL[federal], **_agi(year, 60_000)}, line)
    assert check.status == "SKIPPED"
    assert f"Add line {AGI[year]} of both federal returns" in check.detail


@pytest.mark.parametrize(("form", "federal"), [
    ("az140", "separate"), ("d40", "separate"), ("wi_form1", "separate"), ("form540", "single"), ("d40", "single"),
])
@pytest.mark.parametrize("year", THREE)
@pytest.mark.parametrize("endings", [("", "_2"), ("_a", "_b")])
def test_one_state_return_beside_both_federal_returns(form, federal, year, endings):
    """"combine their individual AGIs from their federal tax returns" (California): 60,000 + 40,000."""
    state, _, line, joint, alone = COUPLES[form]
    persons = _two_persons(year, *endings, status=federal)

    def result(boxes, amount):
        found = _by_key(year, persons, _item(year, form, {**boxes, line: amount}, f"states/{state}"))
        return next(c for (key, relation), c in found.items() if key == form and relation.startswith(f"{line} == f1040."))

    both = result(joint, 100_000)
    assert (both.status, both.rhs) == ("PASS", 100_000) and "together" in both.detail
    assert [result(joint, amount).status for amount in (60_000, 40_000, 0)] == ["FAIL"] * 3
    adjusted = result(joint, 97_000)
    assert adjusted.status == "SKIPPED" and "together is 100000, and line" in adjusted.detail
    # The return of one person takes the income of that person, whatever the key.
    if federal == "separate":
        assert [result(alone, amount).status for amount in (60_000, 40_000)] == ["PASS", "PASS"]
        assert result(alone, 50_000).status == ("FAIL" if endings[0] == "" else "SKIPPED")


def test_two_columns_beside_both_federal_returns():
    """Kentucky, filing status 2: each column has the income of its own federal return."""
    def result(spouse, own):
        boxes = {"filing_status.married_filing_separately_combined": True, "5.a": spouse, "5_b": own}
        return _by_key(2025, _two_persons(2025), _item(2025, "form740", boxes, "states/ky"))["form740", "5_b == f1040.11a"].status

    assert (result(40_000, 60_000), result(0, 60_000), result(30_000, 60_000)) == ("PASS", "FAIL", "FAIL")


def test_two_separate_state_returns_beside_both_federal_returns():
    """60,000 on both Arizona returns: one of them has the income of the wrong person."""
    def results(second):
        forms = [_item(2025, "az140", {"6_filing_status::mfs": True, "12": amount}, "states/az").model_copy(update={"form_key": key})
                 for key, amount in (("az140", 60_000), ("az140_2", second))]
        found = _by_key(2025, _two_persons(2025), *forms)
        return [found[key, "12 == f1040.11a"].status for key in ("az140", "az140_2")]

    assert (results(40_000), results(60_000)) == (["PASS", "PASS"], ["PASS", "FAIL"])


@pytest.mark.parametrize("year", THREE)
def test_michigan_takes_a_joint_return_after_separate_ones_but_not_the_other_way_round(year):
    """"If you filed a joint federal return, you must also file a joint Michigan return. Married couples who file separate
    federal returns may file a separate or joint Michigan return." """
    def result(box, amount, federal, income):
        return _state(year, "mi", "mi1040", {f"7_filing_status::{box}": True, "10": amount},
                      {**FEDERAL[federal], **_agi(year, income)}, "10").status

    assert result("mfj", 100_000, "separate", 60_000) == "SKIPPED"
    assert result("mfs", 60_000, "joint", 100_000) == "FAIL"
    assert (result("mfs", 60_000, "separate", 60_000), result("mfs", 61_000, "separate", 60_000)) == ("PASS", "FAIL")


@pytest.mark.parametrize(("state", "form", "line", "boxes"), [
    ("id", "form40", "7", {"filing_status.married_filing_separately": True}),
    ("ks", "k40", "1", {"filing_status.married_filing_separate": True}),
    ("mn", "m1", "1", {"filing_status_married_filing_separately::yes": True}),
    ("oh", "it1040_oh", "1", {"filing_status::mfs": True}),
])
def test_a_state_that_wants_the_federal_filing_status_has_no_exception(state, form, line, boxes):
    check = _state(2025, state, form, {**boxes, line: 60_000}, {**FEDERAL["joint"], **_agi(2025, 100_000)}, line)
    assert check.status == "FAIL"


@pytest.mark.parametrize("year", THREE)
def test_registered_partners_with_the_california_worksheet(year):
    """Each of the two files as single with the IRS and as "married/RDP filing separately" in California."""
    def result(amount, federal="single", box="mfs"):
        return _state(year, "ca", "form540", {f"filing_status.{box}": True, "13": amount},
                      {**FEDERAL[federal], **_agi(year, 60_000)}, "13")

    assert result(60_000).status == "PASS"
    adjusted = result(58_000)
    assert adjusted.status == "SKIPPED" and "California RDP Adjustments Worksheet" in adjusted.detail
    assert result(58_000, federal="separate").status == "FAIL"
    assert result(58_000, box="single").status == "FAIL"


def test_the_arizona_forms_whose_boxes_cannot_be_read():
    """Forms 140NR and 140PY for 2023 have no field for the filing status, so a difference can be a couple that files apart."""
    for form in ("az140nr", "az140py"):
        def result(amount, federal, form=form):
            return _state(2023, "az", form, {"25": amount}, {**FEDERAL[federal], **_agi(2023, 60_000)}, "25").status

        assert [result(60_000, federal) for federal in FEDERAL] == ["PASS"] * 4
        assert {federal: result(50_000, federal) for federal in FEDERAL} == {
            "joint": "SKIPPED", "separate": "SKIPPED", "single": "FAIL", "head": "FAIL"}


@pytest.mark.parametrize("year", THREE)
@pytest.mark.parametrize(("state", "form", "status", "spouse", "own"), [
    ("de", "pit_res", "filing_status.married_filing_combined_separate", "1a", "1b"),
    ("ky", "form740", "filing_status.married_filing_separately_combined", "5.a", "5_b"),
])
def test_a_couple_that_files_apart_on_one_form(state, form, status, spouse, own, year):
    """"Columns A and B, line 5, must equal your federal adjusted gross income" (Kentucky): 40,000 and 60,000."""
    def result(first, second, federal="joint", income=100_000, box=status):
        return _state(year, state, form, {box: True, spouse: first, own: second},
                      {**FEDERAL[federal], **_agi(year, income)}, own)

    both = result(40_000, 60_000)
    assert (both.status, both.lhs, both.rhs) == ("PASS", 100_000, 100_000) and "two columns" in both.detail
    assert result(40_000, 59_000).status == "FAIL"
    assert (result(0, 100_000).status, result(0, 60_000).status) == ("PASS", "FAIL")
    forgotten = result(0, 60_000).detail
    assert f"line {spouse}, the column of the spouse, is blank" in forgotten and "together have to be 100000" in forgotten
    # With two federal returns each column has the income of its own.
    assert result(40_000, 60_000, "separate", 60_000).status == "PASS"
    assert result(40_000, 60_000, "separate", 40_000).status == "PASS"
    assert result(40_000, 60_000, "separate", 50_000).status == "FAIL"
    # A Form 1040 without a filing status can be the return of both or of one of them.
    unread = {income: _state(year, state, form, {status: True, spouse: 40_000, own: 60_000}, _agi(year, income), own).status
              for income in (100_000, 60_000, 40_000, 50_000)}
    assert unread == {100_000: "PASS", 60_000: "PASS", 40_000: "PASS", 50_000: "FAIL"}
    # Column A is for that filing status only.
    joint = COUPLES[form][3]
    assert _state(year, state, form, {**joint, spouse: 40_000, own: 60_000}, {**FEDERAL["joint"], **_agi(year, 100_000)},
                  own).status == "FAIL"


@pytest.mark.parametrize("year", THREE)
def test_a_couple_that_files_apart_on_one_form_in_dc_has_one_line_4(year):
    boxes = {"filing_status.married_filing_separately_same_return": True}
    assert [_state(year, "dc", "d40", {**boxes, "4": amount}, {**FEDERAL["joint"], **_agi(year, 100_000)}, "4").status
            for amount in (100_000, 60_000)] == ["PASS", "FAIL"]


@pytest.mark.parametrize("year", THREE)
def test_louisiana_line_7(year):
    """The federal income, "0" for one below zero, or Louisiana Schedule E with a mark in the box."""
    def result(amount, income, **boxes):
        return _state(year, "la", "it540", {**boxes, "7": amount}, {**FEDERAL["single"], **_agi(year, income)}, "7")

    assert (result(60_000, 60_000).status, result(48_000, 60_000).status) == ("PASS", "FAIL")
    schedule = result(48_000, 60_000, schedule_e_attached=True)
    assert schedule.status == "SKIPPED" and "Louisiana Schedule E, line 5" in schedule.detail
    assert (result(0, -5000).status, result(-5000, -5000).status) == ("PASS", "FAIL")


@pytest.mark.parametrize("year", THREE)
def test_illinois_leaves_out_a_loss_that_goes_to_other_years(year):
    """A loss of 5,000, of which 2,000 is carried back: line 1 is -3,000."""
    def result(amount, income):
        return _state(year, "il", "il1040", {"1": amount}, {**FEDERAL["single"], **_agi(year, income)}, "1")

    assert result(-5000, -5000).status == "PASS"
    reduced = result(-3000, -5000)
    assert reduced.status == "SKIPPED" and "goes to other years" in reduced.detail
    assert result(-6000, -5000).status == "FAIL"
    assert result(3000, 5000).status == "FAIL"


@pytest.mark.parametrize("year", (2024, 2025))
def test_iowa_line_2_goes_below_zero(year):
    """Wages of 10,000. 2024: 10,000 - 14,600 = -4,600. 2025: 10,000 - 15,750 = -5,750, and with 500 on line 13b -6,250."""
    deduction, standard = ("12", 14_600) if year == 2024 else ("12e", 15_750)

    def result(amount, taxable=0, income=10_000, **more):
        federal = {**FEDERAL["single"], **_agi(year, income), deduction: standard, "14": standard, "15": taxable, **more}
        return _state(year, "ia", "ia1040", {"1c": income, "1d": standard, "2": amount}, federal, "2")

    right = result(10_000 - standard)
    assert (right.status, right.rhs) == ("PASS", 10_000 - standard)
    zero = result(0)
    assert (zero.status, zero.rhs) == ("FAIL", 10_000 - standard)
    assert result(standard - 10_000).status == "FAIL"
    if year == 2025:
        assert (result(-6250, **{"13b": 500}).status, result(-5750, **{"13b": 500}).status) == ("PASS", "FAIL")
    # Above zero it is line 15 of Form 1040.
    assert result(5000, taxable=5000, income=standard + 5000).status == "PASS"
    assert result(4000, taxable=5000, income=standard + 5000).status == "FAIL"


@pytest.mark.parametrize("year", (2024, 2025))
def test_colorado_line_1_and_the_refund_lines(year):
    """Wages of 10,000 and the standard deduction as in Iowa; and 50,000 of income with and without the TABOR refund."""
    standard, first = (14_600, 31) if year == 2024 else (15_750, 34)

    def result(line, amounts, income, taxable):
        federal = {**FEDERAL["single"], **_agi(year, income), "14": standard, "15": taxable}
        return _state(year, "co", "dr0104", amounts, federal, line)

    negative = result("1", {"1": 10_000 - standard}, 10_000, 0)
    assert negative.status == "SKIPPED" and f"has {10_000 - standard}" in negative.detail
    zero = result("1", {"1": 0}, 10_000, 0)
    assert zero.status == "SKIPPED" and f"is {10_000 - standard}, and line 1 has 0" in zero.detail
    for amount in (-1000, 500, 10_000, standard - 10_000):
        wrong = result("1", {"1": amount}, 10_000, 0)
        assert (wrong.status, wrong.rhs) == ("FAIL", 10_000 - standard)
    assert result("1", {"1": 0}, standard, 0).status == "PASS"
    assert [result("1", {"1": amount}, 50_000, 34_000).status for amount in (34_000, -1000)] == ["PASS", "FAIL"]

    refund = str(first + 4)
    blank = result(str(first), {"1": 34_000}, 50_000, 34_000)
    assert blank.status == "SKIPPED" and "fill them in if you claim it" in blank.detail
    assert result(str(first), {str(first): 50_000, str(first + 3): 50_000, refund: 326}, 50_000, 34_000).status == "PASS"
    assert result(str(first), {str(first): 48_000, str(first + 3): 48_000, refund: 326}, 50_000, 34_000).status == "FAIL"
    assert result(str(first), {refund: 326}, 50_000, 34_000).status == "FAIL"


@pytest.mark.parametrize(("state", "form", "line", "mark"), [
    ("dc", "d40", "4", {"4.loss": True}), ("ks", "k40", "1", {"1.negative": True}), ("ma", "form1", "b", {"b_loss": True}),
    ("oh", "it1040_oh", "1", {"1_neg": "-"}), ("va", "va760", "1", {"line1_loss::yes": True}),
])
@pytest.mark.parametrize("year", (2023, 2025))
def test_a_loss_with_a_mark_in_place_of_the_minus_sign(state, form, line, mark, year):
    """"if minus, enter amount and fill in oval" (D.C.): an income of -5,000 is 5,000 with the mark."""
    def result(amount, marks, income=-5000):
        return _state(year, state, form, {**marks, line: amount}, {**FEDERAL["single"], **_agi(year, income)}, line)

    marked = result(5000, mark)
    assert (marked.status, marked.lhs) == ("PASS", -5000)
    assert result(-5000, mark).status == result(-5000, {}).status == "PASS"
    assert result(5000, {}).status == result(4000, mark).status == result(5000, mark, 5000).status == "FAIL"


@pytest.mark.parametrize(("state", "form", "line", "years"), [
    ("az", "az140nr", "25", (2023,)), ("az", "az140py", "25", (2023,)), ("dc", "d40", "4", THREE), ("il", "il1040", "1", THREE),
    ("mi", "mi1040", "10", THREE), ("mn", "m1", "1", THREE), ("oh", "it1040_oh", "1", THREE), ("or", "or40", "7", THREE),
    ("ut", "tc40", "4", THREE),
])
def test_a_state_line_that_takes_form_1040_nr_too(state, form, line, years):
    for year in years:
        def result(amount, year=year):
            return _state(year, state, form, {line: amount}, {"filing_status.single": True, **_agi(year, 30_000)}, line, "f1040nr")

        good = result(30_000)
        assert good.status == "PASS" and f"(f1040nr.{AGI[year]})" in good.detail
        assert result(28_000).status == "FAIL"


def test_a_state_line_that_names_form_1040_alone_is_a_note_for_a_nonresident():
    check = _state(2025, "ny", "it201", {"19": 30_000}, {"filing_status.single": True, **_agi(2025, 30_000)}, "19", "f1040nr")
    assert check.status == "SKIPPED"
    assert "attach" not in check.detail and "compare line 19 with line 11a of Form 1040-NR yourself" in check.detail


@pytest.mark.parametrize("year", (2024, 2025))
@pytest.mark.parametrize("returned", ["f1040", "f1040nr"])
def test_a_state_line_in_a_year_with_two_residencies(year, returned):
    """The state takes the income of the return (60,500), not that of its statement (20,000)."""
    def result(state, form, line, amount):
        items = [_item(year, key, lines) for key, lines in _two_parts(year, returned, year == 2025).items()]
        items.append(_item(year, form, {line: amount}, f"states/{state}"))
        (found,) = [c for c in _checks(items) if c.form_key == form and c.relation.startswith(f"{line} == f1040.")]
        return found.status

    # Without the labels of 2025 a return that agrees with the other form is a note.
    named = {"f1040": "PASS", "f1040nr": "PASS" if year == 2025 else "SKIPPED"}[returned]
    assert (result("mn", "m1", "1", 60_500), result("mn", "m1", "1", 61_000)) == (named, "FAIL")
    if returned == "f1040":
        assert (result("ny", "it201", "19", 60_500), result("ny", "it201", "19", 61_000)) == ("PASS", "FAIL")
    elif year == 2025:
        assert result("ny", "it201", "19", 60_500) == "SKIPPED"


# ---------------------------------------------------------------------------
# Whole filings, each worked by hand on the forms: what fails, and nothing else
# ---------------------------------------------------------------------------


def _property(line_5: int, *schedules: dict[str, object]) -> dict[str, dict[str, object]]:
    return {"f1040": {"8": line_5}, "sched_1": {"5": line_5, "10": line_5}} | {
        f"sched_e{f'__{number}' if number > 1 else ''}": lines for number, lines in enumerate(schedules, 1)}


def _foreign_tax(credit: int, *forms: dict[str, object]) -> dict[str, dict[str, object]]:
    return {"f1040": {"20": credit}, "sched_3": {"1": credit, "8": credit}} | {
        f"f1116{f'__{number}' if number > 1 else ''}": lines for number, lines in enumerate(forms, 1)}


# Three businesses of two spouses: 40,000 - 5,000 + 12,000 = 47,000. Self-employment tax of 35,000 is 4,945.41 and of 12,000 is
# 1,695.55, together 6,640.96; the halves are 2,472.71 and 847.78.
_BUSINESSES = {
    "sched_1": {"3": 47_000, "10": 47_000, "15": 3321, "26": 3321}, "sched_2": {"4": 6640, "21": 6640},
    "f1040": {"8": 47_000, "10": 3321, "23": 6640}, "sched_c": {"31": 40_000}, "sched_c__2": {"31": -5000},
    "sched_c__3": {"31": 12_000}, "sched_se": {"12": 4945, "13": 2473}, "sched_se__2": {"12": 1696, "13": 848}}
# Three students: 2,000 of the American opportunity credit is refundable, and 3,000 + 800 is not.
_STUDENTS = {"f1040": {"20": 3800, "29": 2000}, "sched_3": {"3": 3800, "8": 3800}, "f8863": {"8": 2000, "19": 3800, "30": 2500},
             "f8863__2": {"30": 2500}, "f8863__3": {"31": 4000}}
# Benefits of 7,500 for one child: 5,000 are excluded, and 2,500 are income on line 1e.
_BENEFITS = {"f1040": {**_agi(2025, 102_500), "1e": 2500},
             "f2441": {"12": 7500, "15": 7500, "21": 5000, "25": 5000, "26": 2500, "27": 3000, "28": 5000}}
_CREDIT_3A = {"f1040": {"24a": 1000, "27a": 3000, "31": 200, "32a": 3200}, "sched_3": {"9": 200, "15": 200},
              "sched_3a": {"1a": 3200, "1b": 200, "2": 3000, "3": 1000, "5": 1000, "6": 2000}}

FILINGS: dict[str, tuple[int, dict[str, dict[str, object]], set[tuple[str, str]]]] = {
    "three businesses, one with a loss, and two Schedules SE": (2025, _BUSINESSES, set()),
    "the third business is forgotten": (
        2025, {**_BUSINESSES, "sched_1": {**_BUSINESSES["sched_1"], "3": 35_000}},
        {("sched_c", "31"), ("sched_c__2", "31"), ("sched_c__3", "31")}),
    "a rental loss": (2024, _property(-8000, {"25": -8000, "26": -8000}), set()),
    "the income of an estate beside rentals that come to nothing": (2024, _property(1200, {"26": 0, "37": 1200, "41": 1200}), set()),
    "a rental and a partnership that cancel each other": (2024, _property(0, {"26": 5000, "32": -5000, "41": 0}), set()),
    "a rent paid in crops alone (Form 4835)": (2025, _property(3000, {"40": 3000, "41": 3000}), set()),
    # "use the same Schedule E on which you entered the combined totals for Part I"
    "seven rentals and an S corporation, all totals on the third schedule": (
        2025, _property(7500, {"21.a": 3000}, {"21.a": 500}, {"26": 9000, "32": -1500, "41": 7500}), set()),
    "the totals of Part I and of Part II on two schedules": (
        2025, _property(7000, {"26": 5000}, {"32": 2000, "41": 7000}), {("sched_e", "41")}),
    "three Forms 1116 with the summary on the third": (
        2023, _foreign_tax(1000, {"24": 300}, {"24": 200}, {"24": 500, "27": 300, "28": 200, "30": 500, "35": 1000}), set()),
    "only one of two foreign tax credits is carried": (
        2025, _foreign_tax(1200, {"24": 1200, "27": 300, "28": 1200, "35": 1500}, {"24": 300}), {("f1116", "35")}),
    "three students": (2024, _STUDENTS, set()),
    "the two credits for students exchanged": (
        2024, {**_STUDENTS, "f1040": {"20": 2000, "29": 3800}, "sched_3": {"3": 2000, "8": 2000}}, {("f8863", "8"), ("f8863", "19")}),
    "benefits for child care above the limit": (2025, _BENEFITS, set()),
    "the taxable benefits are not on Form 1040": (2025, {**_BENEFITS, "f1040": _agi(2025, 100_000)}, {("f2441", "26")}),
    "Schedule B with interest alone": (2025, {"f1040": {"2b": 2000, "3b": 900}, "sched_b": {"2": 2000, "4": 2000}}, set()),
    "interest and dividends exchanged": (
        2024, {"f1040": {"2b": 700, "3b": 2000}, "sched_b": {"2": 2000, "4": 2000, "6": 700}}, {("sched_b", "4"), ("sched_b", "6")}),
    # "If you file Schedule B, include this amount on line 5" (Instructions for Form 8814)
    "a child's dividends on Form 1040 and not on Schedule B": (2025, {"f1040": {"3b": 2500}, "sched_b": {"6": 2000}}, {("sched_b", "6")}),
    "two children on Schedule 8812": (
        2024, {"f1040": {"11": 60_000, "19": 3080, "28": 920}, "sched_8812": {"1": 60_000, "14": 3080, "27": 920}}, set()),
    "both parts of Form 8959": (
        2026, {"f1040": {"23": 550}, "sched_2": {"11": 100, "15": 100, "17b": 450, "17d": 450, "20": 450, "21": 550},
               "f8959": {"7": 450, "12": 450, "18": 100}}, set()),
    "Schedule 3-A": (2026, _CREDIT_3A, set()),
    "Schedule 3-A begins with the wrong line": (
        2026, {**_CREDIT_3A, "sched_3a": {**_CREDIT_3A["sched_3a"], "1a": 3000}}, {("sched_3a", "1a")}),
}


@pytest.mark.parametrize("name", FILINGS)
def test_a_filing_worked_by_hand(name):
    year, forms, wrong = FILINGS[name]
    checks = _checks([_item(year, key, lines) for key, lines in forms.items()])
    assert {(c.form_key, c.relation.partition(" ==")[0]) for c in checks if c.status == "FAIL"} == wrong


@pytest.mark.parametrize(("year", "income", "limit"), [
    # 2025: 40,000 - 30% x 50,000 = 25,000, and half of it; 40,000 - 30% x 10,000 = 37,000, and half of it.
    (2025, 300_000, 12_500), (2025, 260_000, 18_500),
    # 2026: 40,400 - 30% x (300,000 - 252,500) = 26,150, and half of it.
    (2026, 300_000, 13_075),
])
def test_the_limit_on_state_taxes_of_a_separate_return_goes_down(year, income, limit):
    """The worksheet in the instructions for Schedule A (2025) takes the 30% off the whole amount, and a married person who files a
    separate return then has half of the rest."""
    forms = {"f1040nr": {"filing_status.married_filing_separately": True, **_agi(year, income)}, "sched_a_nr": {"1a": 30_000, "1b": 20_000}}
    assert _check(year, forms, "sched_a_nr", "sched_a_nr.1b ==").rhs == limit


# ---------------------------------------------------------------------------
# The names and numbers of two spouses
# ---------------------------------------------------------------------------


def _names(year: int, status: str, forms: dict[str, tuple[str, str]]) -> dict[str, str]:
    """Alex Muster and Kim Beispiel. The identity results of a Form 1040 with these forms beside it, by field."""
    main = _item(year, "f1040", {
        f"filing_status.{status}": True, "name.first": "Alex T.", "name.last": "Muster", "identifying_number": "999-88-0001",
        "spouse.first_name": "Kim", "spouse.last_name": "Beispiel", "spouse.identifying_number": "999-88-0002"})
    others = [_item(year, key, {"name": name, "identifying_number": number}) for key, (name, number) in forms.items()]
    return {check.field: check.status for check in verify_filing([main, *others], rehearsal=year == 2026).identity}


@pytest.mark.parametrize("year", YEARS)
@pytest.mark.parametrize("form", ["sched_se", "sched_c"])
def test_the_schedules_of_two_spouses_have_their_own_names(year, form):
    """"Show the name of the spouse with self-employment income on Schedule SE" (Joint Returns); "Name of proprietor"."""
    both = ("Alex Muster & Kim Beispiel", "999-88-0001")
    alex, kim = ("Alex T. Muster", "999-88-0001"), ("Kim Beispiel", "999-88-0002")

    def result(status="mfj", **forms):
        found = _names(year, status, {"sched_2": both, **forms})
        return found["name"], found["identifying_number"]

    assert result(**{form: alex, f"{form}__2": kim}) == ("PASS", "PASS")
    assert result(**{form: kim}) == ("PASS", "PASS")
    # A number of nobody on the return, and the name of the other spouse.
    assert result(**{form: ("Kim Beispiel", "999-88-0003")}) == ("FAIL", "FAIL")
    assert result(**{form: ("Alex Muster", "999-88-0002")}) == ("FAIL", "PASS")
    # A person who does not file jointly has no form of the other one.
    assert result("mfs", **{form: kim})[1] == "FAIL"
    # Schedule 2 belongs to both, so its number is the first one.
    assert _names(year, "mfj", {"sched_2": ("Alex Muster & Kim Beispiel", "999-88-0002")})["identifying_number"] == "FAIL"


def test_two_federal_returns_are_of_two_persons():
    items = [_item(2025, "f1040", {"name.first": first, "name.last": "Muster", "identifying_number": number}).model_copy(
        update={"form_key": key}) for key, first, number in (("f1040", "Alex", "999-88-0001"), ("f1040_2", "Kim", "999-88-0002"))]
    found = {check.field: check for check in verify_filing(items).identity}
    assert found["identifying_number"].status == "SKIPPED"
    assert "Verify each federal return in a call of its own" in found["identifying_number"].detail
