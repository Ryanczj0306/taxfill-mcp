"""The calculator against the whole returns of 2026 worked by hand by someone who had not seen it (ADR-0003, verification
rule): e01 to e21 of ``data/hand_cases_2026/``, on the forms of 2026, some of them drafts.

Every line of every form is compared, both ways, and every checkbox, text and refusal the case names. Not compared, because
the calculator has no place for them: the lines of a worksheet but the last, which stands on a form, the cells of Form
8843, the due date and the day a test was met."""
import copy

import pytest

import hand_cases
from hand_cases import WORKSHEET, compare, compare_cells, compare_worksheet
from taxfill_core.compute_return import NOTE_CODES, compute_return

CASES = {id_.partition("_")[0]: hand_cases.load(id_) for id_ in hand_cases.ids(2026)}
# Without an amount: who is a resident in the year of a change from F-1 to H-1B.
RESIDENCE = ("e19a", "e19b")
# Not done yet, and whose part it is. A case that agrees has to come off (a strict xfail), so at the end this is empty.
OPEN = {
    "e04": "residents", "e06": "residents", "e06b": "residents", "e07": "residents", "e09": "residents", "e11": "residents",
    "e15": "abroad", "e16": "abroad", "e17": "abroad", "e18": "abroad",
    "e20": "stub", "e21": "stub",
}


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    hand_cases.read_the_law_once(monkeypatch)


def test_every_whole_return_is_here():
    assert len(CASES) == 25 and set(OPEN) <= set(CASES) - set(RESIDENCE)
    assert not any(case["refuse"] for case in CASES.values())


@pytest.mark.parametrize("id_", [
    pytest.param(id_, marks=pytest.mark.xfail(strict=True, reason=f"open: {OPEN[id_]}") if id_ in OPEN else ())
    for id_ in CASES if id_ not in RESIDENCE])
def test_every_line(id_, tmp_path):
    result, *_ = hand_cases.settle(CASES[id_], tmp_path)
    assert result.problems == []
    done, expected = compute_return(result.facts), CASES[id_]["expected"]
    assert done.year == 2026 and {n.code for n in done.notes} <= NOTE_CODES
    compare(done, expected)
    compare_worksheet(done, expected.get(WORKSHEET))
    compare_cells(done, expected["cells_by_pack_key"])


@pytest.mark.parametrize("id_", RESIDENCE)
def test_who_is_a_resident(id_, tmp_path):
    case = copy.deepcopy(CASES[id_])
    assert case["facts"]["answers"]["wages_with_withholding_in_2026"] and not case["facts"]["documents"]
    case["facts"]["documents"] = [{"form": "W-2", "box_1": 60000, "box_2": 7000, "box_5": 15000, "box_6": 217.5}]
    result, *_ = hand_cases.settle(case, tmp_path)
    assert result.problems == []
    done, expected, found = compute_return(result.facts), case["expected"], result.facts.residency
    assert (done.form, f"{found.status} alien for the whole year") == (expected["form"], expected["residence_2026"])
    assert found.starting_date is None and expected.get("residency_starting_date", "2026-01-01") == "2026-01-01"
    assert expected["dual_status"] is False

    test, days, student = expected["substantial_presence_test"], found.result["spt"], found.result["exempt_years"]
    assert [days[f"days_{y}_year"] for y in ("current", "first_preceding", "second_preceding")] == [
        test[f"days_counted_{y}"] for y in (2026, 2025, 2024)]
    assert (days["weighted_days"], days["meets_spt"], test["needed"]) == (test["testing_days"], test["met"], 183)
    assert student["fully_exempt_years"] + student["partially_exempt_years"] == test["student_years_not_counted"]
    assert student["exempt_period_days"].get("2026", 0) == test.get("days_excluded_2026", 0)

    cells = expected.get("cells_by_pack_key", {})
    assert ("f8843" in cells) == expected["form_8843_with_the_2026_return"]
    if cells:
        cells["sched_oi"]["k.no"] = True  # of the wages added here
        assert cells["sched_oi"].pop("f.details") == "October 1, 2026: F-1 to H-1B"
        assert done.entries["sched_oi"]["f.details"] == "Changed status from F-1 to H-1B on 10/01/26"
    compare_cells(done, cells)
