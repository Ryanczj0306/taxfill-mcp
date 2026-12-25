"""The table of moved lines against what was read off the forms at other times by others: the form packs, with the arithmetic
the forms print, ``form_lines`` in the year's knowledge, and the list of the one who worked the hand cases. A wrong number
would put a right figure on a wrong line."""
import re

import pytest
import yaml

import hand_cases
from taxfill_core.compute.engine import YEARS, law
from taxfill_core.compute.lines import LINES, STEPS, form_of, printed
from taxfill_core.compute.models import Ref
from taxfill_core.compute.sheet import Sheet
from taxfill_core.discovery import load_form_pack

# The key of form_lines and the name of the same line here. None in the knowledge: the year's form has no line for it.
KNOWN = {
    "f1040.sched_1a": ("f1040", "schedule_1a"), "f1040nr.sched_1a": ("f1040nr", "schedule_1a"),
    "f1040.charitable_nonitemizer": ("f1040", "gifts"), "f1040nr.charitable_nonitemizer": ("f1040nr", "gifts"),
    "f1040nr.itemized": ("f1040nr", "deduction"), "f1040.total_other_payments": ("f1040", "credits"),
    "sched1a.tips": ("sched_1a", "tips_left"), "sched1a.overtime": ("sched_1a", "overtime_left"),
    "sched1a.car_loan": ("sched_1a", "car_left"), "sched1a.senior": ("sched_1a", "seniors_left"),
    "sched1a.total": ("sched_1a", "total"), "sched2.additional_medicare": ("sched_2", "medicare_on_wages"),
    "sched2.niit": ("sched_2", "net_investment"), "sched_a.gifts_total": ("sched_a", "gifts"), "sched_a.total": ("sched_a", "total"),
}
# Two entries in each year for one line of the table: the knowledge has 24 and 18 under a key that is empty in 2026, where
# "total tax" is on three lines and Form 8959 has two totals.
SPLIT = {
    2025: {"f1040.total_tax": ("f1040", "total_tax"), "f8959.total_tax": ("f8959", "for_schedule_2")},
    2026: {"f8959.wage_rrta_tax": ("f8959", "for_schedule_2")},
}


def lines_of(form, year):
    return {f.line: f.type for f in load_form_pack(form, year, "federal").fields}


@pytest.mark.parametrize("form", LINES)
def test_every_number_is_a_line_of_its_years_form(form):
    for name in LINES[form]:
        numbers = [printed(form, name, year) for year in YEARS]
        assert len(set(numbers)) > 1, f"{name}: a line that does not move is written by its number"
        for year, number in zip(YEARS, numbers, strict=True):
            lines = lines_of(form, year)
            assert name not in lines and (number is None or lines[number] == "money"), (name, year)
    for year in YEARS:
        numbers = [n for name in LINES[form] if (n := printed(form, name, year))]
        assert len(set(numbers)) == len(numbers)


@pytest.mark.parametrize("year", YEARS)
def test_the_knowledge_has_the_same_lines(year):
    entries = {**law(year).form_lines, **law(year).model_extra.get("return_calculator", {}).get("form_lines", {})}
    found = {key: getattr(e, "line", None) or (e.get("line") if isinstance(e, dict) else None) for key, e in entries.items()}
    compared = {key: row for key, row in {**KNOWN, **SPLIT[year]}.items() if key in found}
    assert len(compared) >= len(KNOWN) - 1
    assert {key: found[key] for key in compared} == {key: printed(*row, year) for key, row in compared.items()}


def test_the_hand_cases_were_worked_on_the_same_lines():
    """``line_numbers`` of rules_2026.yaml, by the lines of 2026: '6': 'net investment income tax (2025: 12)'."""
    told = yaml.safe_load((hand_cases.DATA / "hand_cases_2026" / "rules_2026.yaml").read_text(encoding="utf-8"))["line_numbers"]
    told = {form.rpartition(" (")[0]: {key.partition(",")[0]: text for key, text in rows.items()} for form, rows in told.items()}
    compared = 0
    for form, title in (("f1040", "Form 1040"), ("f1040nr", "Form 1040-NR"), ("sched_2", "Schedule 2"), ("sched_a", "Schedule A"),
                        ("sched_a_nr", "Schedule A (Form 1040-NR)")):
        for name, (old, new) in LINES[form].items():
            if (text := told[title].get(new)) is not None:
                assert text.startswith("new:") if old is None else re.search(rf"\(2025:[^)]*\b{old}\b", text), (form, name, text)
                compared += 1
    assert compared == 20 and told["Schedule 8812"]["1"].startswith("reads Form 1040 line 11b (2025: 11a)")
    assert told["Schedule 2"]["13a to 13z"].endswith("(2025: 17a to 17z)") and LINES["sched_2"]["nec"] == ("17o", "13o")
    for part, about in (("tips", "tips"), ("overtime", "overtime"), ("car", "car loan interest"), ("seniors", "seniors")):
        old, new = LINES["sched_1a"][f"{part}_left"]
        assert re.fullmatch(rf"\d+ to {new} \(2025: \d+ to {old}\)", told["Schedule 1-A"][about])


def by_name(form, relation, year):
    """A relation of the pack with the table's names in place of the numbers: '24a == 22 + 23' is 'total_tax == 22 + 23'."""
    def name(match):
        other = match[1] or form
        back = {printed(other, n, year): n for n in LINES.get(other, ())}
        return (f"{other}." if match[1] else "") + back.get(match[2], match[2])
    return re.sub(r"\b(?:([a-z]\w*)\.)?([0-9]+[a-z]*)\b", name, relation)


def test_the_forms_print_the_same_sums_every_year():
    same = {
        "f1040": {"total_tax == 22 + 23", "credits == 27a + 28 + 29 + 30 + 31", "schedule_1a == sched_1a.total"},
        "f1040nr": {"total_tax == 22 + 23d", "credits == 28 + 29 + 30 + 31", "schedule_1a == sched_1a.total"},
        "sched_1a": {"seniors_left == seniors_you + seniors_spouse",
                     "total == tips_left + overtime_left + car_left + seniors_left",
                     "total == f1040.schedule_1a", "total == f1040nr.schedule_1a"},
        "f8959": {"for_schedule_2 == sched_2.medicare_on_wages"}, "f8960": {"17 == sched_2.net_investment"},
        "sched_8812": {"1 == f1040.child_credit_income"}, "sched_a_nr": {"total == f1040nr.deduction"},
    }
    for form, sums in same.items():
        for year in YEARS:
            pack = load_form_pack(form, year, "federal")
            assert sums <= {by_name(form, r, year) for r in (*pack.relations, *pack.cross_form)}, (form, year)


def test_the_lines_of_a_part_of_schedule_1a_follow_one_another():
    """Read on the form: Parts II to IV each end in the same eight steps, and Part V starts right after them."""
    for year in YEARS:
        for part in ("tips", "overtime", "car"):
            first, *rest = (printed("sched_1a", f"{part}_{step}", year) for step in STEPS)
            assert [int(n) for n in rest] == list(range(int(re.sub(r"\D", "", first)) + 1, int(rest[-1]) + 1))
        assert int(printed("sched_1a", "seniors_income", year)) == int(printed("sched_1a", "car_left", year)) + 1


def test_a_name_that_is_not_in_the_table_is_the_number():
    assert printed("f1040", "16", 2025) == printed("f1040", "16", 2026) == printed("f8949_2", "16", 2026) == "16"
    assert printed("f1040", "total_tax", 2031) == "24a"  # until a year's column says otherwise
    assert (form_of("f8949_2"), form_of("sched_2"), form_of("f1040nr")) == ("f8949", "sched_2", "f1040nr")


def test_a_line_the_years_form_does_not_have():
    old, new = Sheet(2025), Sheet(2026)
    assert not old.prints("f1040", "gifts") and new.prints("f1040", "gifts")
    assert not old.prints("sched_a", "8d") and new.prints("sched_a", "8d")  # one that did not move, by its number
    assert old.amount("f1040", "gifts") == 0
    with pytest.raises(ValueError, match="gifts"):
        old.put("f1040", "gifts", 1, "answer", "entered")
    new.put("f1040", "total_tax", 7, "calculation", "copy", [Ref(form="f1040", line="total_tax")])
    assert new.forms["f1040"]["24a"].source.inputs == [Ref(form="f1040", line="24a")] and new.amount("f1040", "total_tax") == 7


def test_a_sum_that_not_every_year_prints_is_worked_on_the_way():
    # Schedule 2: 15 of uncollected tax. In 2026 it runs through lines 17d and 20; nothing is on line 15, which stays blank.
    for year, lines in ((2025, ["13", "21"]), (2026, ["17c", "17d", "20", "21"])):
        s = Sheet(year)
        s.put("sched_2", "uncollected", 15, "document", "sum_boxes", [Ref(document_id="d", box="12a")])
        assert s.derive("sched_2", "21") == 15 and list(s.forms["sched_2"]) == lines
    # A sum that every year prints is the scope's to work, and to leave blank: Form 1040-NR line 23d.
    for year in YEARS:
        s = Sheet(year)
        s.put("f1040nr", "22", 40, "calculation", "add", [])
        s.put("f1040nr", "23a", 0, "calculation", "add", [])
        assert s.derive("f1040nr", "total_tax") == 40 and "23d" not in s.forms["f1040nr"]
