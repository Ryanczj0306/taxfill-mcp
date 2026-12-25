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
    packs = [load_pack(path) for path in FORMPACKS.glob("federal/*/*/pack.yaml")]
    ruled = {(pack.form, rule.partition(" == ")[0]) for pack in packs for rule in pack.cross_form}
    assert set(cross_form._FEDERAL) <= ruled
    assert set(cross_form._BESIDE) <= {pack.form for pack in packs}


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
    forms = {"f1040nr": {**_agi(2025, 90_000), "2b": 1800}, "f2441": {"3": 3000, "7": 90_000}, "sched_b": {"4": 1800}}
    for key, start in (("f2441", "7 == f1040."), ("sched_b", "4 == f1040.")):
        check = _check(2025, forms, key, start)
        assert check.status == "SKIPPED" and "which has Form 1040-NR ('f1040nr')" in check.detail
        assert "attach" not in check.detail
    assert _check(2025, forms, "f2441", "7 == f1040nr.").status == "PASS"
    assert "compare line 4 with line 2b of Form 1040-NR yourself" in _check(2025, forms, "sched_b", "4 ==").detail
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
