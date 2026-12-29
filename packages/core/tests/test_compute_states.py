"""Form 540 and Form IT-201 of 2025. Every expected figure is worked by hand beside it from the official booklets and
instructions; the tax tables are compared as a whole. All people and amounts are invented."""
import hashlib
from datetime import date

import pytest

from taxfill_core import calc, form_8959
from taxfill_core.compute import engine
from taxfill_core.compute.models import Dependent, FactDocument, FactsResult, Residency, ReturnFacts
from taxfill_core.compute.states import (
    QUESTIONS,
    StateAnswerError,
    ca,
    load_state_answers,
    ny,
    returns_from_workspace,
    save_state_answer,
    state_returns,
)
from taxfill_core.compute.states.base import STATE_OPS
from taxfill_core.compute.sheet import OPS
from taxfill_core.schemas.profile import Profile
from taxfill_core.workspace import Workspace, WorkspaceConflictError

SINGLE, JOINT, HEAD, WIDOWED = "single", "married_filing_jointly", "head_of_household", "qualifying_surviving_spouse"
SAID = {
    "birth_date": date(1985, 6, 1), "blind": False, "claimed_as_dependent": False, "other_items": [], "marketplace_insurance": False,
    "foreign_accounts": False, "itemizable_items": "none", "estimated_payments": "none", "extension": "no",
    "prior_year_overpayment_applied": "none", "interest_adjustments": False, "dividend_adjustments": False, "foreign_trust": False,
    "main_home_in_us": True, "ssn_valid_for_work": True, "eic_child_of_another": False, "eic_disallowed_before": False,
    "child_care": False,
}
CA = {"both_residents": True, "health_coverage": True, "renter": False, "use_tax": "0.00", "paid_ahead": "0.00", "us_dividends": "0.00",
      "state_items": []}
NY = {"both_residents": True, "city": "neither", "yonkers_work": False, "retirement_414h": "0.00", "college_savings": "0.00",
      "use_tax": "0.00", "paid_ahead": "0.00", "us_dividends": "0.00", "state_items": []}


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    for module in (calc, form_8959):
        for name in ("load_knowledge", "_load_federal"):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, lambda *a, **k: engine.law(2025))


def w2(state, wages, withheld="0", **more):
    return "W-2", {"1": wages, "2": "5000", "15_state": state, "16": wages, "17": withheld, **{k.strip("_"): v for k, v in more.items()}}


def given(*documents, status=SINGLE, kids=0, **answers):
    people = ("taxpayer", "spouse") if status == JOINT else ("taxpayer",)
    said = {f"{p}.{k}": v for p in people for k, v in {**SAID, **({"resident_all_year": True} if p == "spouse" else {})}.items()}
    said |= {k if "." in k else f"taxpayer.{k}": v for k, v in answers.items()}
    return ReturnFacts(
        year=2025, form="1040", filing_status=status, residency=Residency(status="resident", citizen=True),
        documents=[FactDocument(id=f"d{i}", kind=kind, payer=f"Payer {i}", boxes=boxes) for i, (kind, boxes) in enumerate(documents)],
        dependents=[Dependent(name=f"Kid {n}", relationship="child", born=date(2015, 1, 1), has_ssn=True, us_status=True)
                    for n in range(1, kids + 1)], answers=said)


def federal(facts, **amounts):
    """A finished federal return with these lines, in place of one the calculator worked: what a state reads of it."""
    from taxfill_core.compute.models import ComputedReturn, Line, Outcome, Source

    wages = sum(int(float(d.boxes["1"])) for d in facts.documents if d.kind == "W-2")
    lines = {"1a": wages, "1z": wages, "2b": 0, "3b": 0, **{k.strip("_"): v for k, v in amounts.items()}}
    total = lines["1z"] + lines["2b"] + lines["3b"]
    lines |= {"9": total, "11a": total}
    source = Source(kind="calculation", op="add")
    return ComputedReturn(year=2025, form="1040", filing_status=facts.filing_status, scope_id="resident_common",
                          forms={"f1040": {k: Line(amount=v, source=source) for k, v in lines.items() if v}},
                          outcome=Outcome(kind="even", amount=0))


def california(facts, lines=None, **said):
    return ca.return_of(facts, federal(facts, **(lines or {})), {k: v for k, v in {**CA, **said}.items() if v is not None})


def new_york(facts, lines=None, **said):
    return ny.return_of(facts, federal(facts, **(lines or {})), {k: v for k, v in {**NY, **said}.items() if v is not None})


def amounts(result, form=None):
    assert result.computed is not None, result.problems
    return {k: v.amount for k, v in result.computed.forms[form or result.form].items()}


def codes(result):
    assert result.computed is None
    return {p.code for p in result.problems}


def outcome(result):
    assert result.computed is not None, result.problems
    return result.computed.outcome.kind, result.computed.outcome.amount


# ── the printed tables ───────────────────────────────────────────────────────
# "from,to,single,joint,head of household" of every row, as read out of the official tables, and the SHA-256 of that text.
# California: ftb.ca.gov/forms/2025/2025-540-taxtable.pdf. New York: tax.ny.gov/pit/file/tax-tables/it201i-2025.htm.
def printed(rows, tax):
    return hashlib.sha256("\n".join(
        ",".join(map(str, (low, high, *(tax(low, s) for s in (SINGLE, JOINT, HEAD))))) for low, high in rows).encode()).hexdigest()


def test_every_cell_of_the_california_table():
    rows = [(1, 50), *((n, min(n + 99, 100000)) for n in range(51, 100000, 100))]
    assert len(rows) == 1001
    assert printed(rows, ca.tax) == "93aeeedf4aa4bc8fc251f55985c7f43e556bdfd76add9c3860dfed458087492f"
    for low, high in rows:  # one tax for the whole row, and a surviving spouse as a couple
        assert ca.tax(low, SINGLE) == ca.tax(high, SINGLE) and ca.tax(high, WIDOWED) == ca.tax(low, JOINT)
    assert [ca.tax(30000, s) for s in (SINGLE, JOINT, HEAD)] == [564, 378, 378]  # the printed row 29,951 to 30,050


@pytest.mark.parametrize("first,tax,digest", [
    (13, lambda n, s: ny.state_tax(n, n, s)[0], "8897a9be46fa5d74b7d4a2a2796ba800288222fca8b5a011243d82115fa5cd8a"),
    (18, lambda n, s: ny.city_tax(n, s)[0], "60fa5f2b448b9fc02cd9597f90d6fd427c05c56b70e4348fefe217ae27d49d31"),
])
def test_every_cell_of_the_new_york_tables(first, tax, digest):
    rows = [(0, first), (first, 25), (25, 50), *((n, n + 50) for n in range(50, 65000, 50))]
    assert len(rows) == 1302 and printed(rows, tax) == digest
    for low, high in rows:  # "at least ... but less than"
        assert tax(low, HEAD) == tax(high - 1, HEAD)


def test_the_schedules_above_the_tables():
    # The booklet's own example, p. 75: a couple with 125,000: 3,974.82 + 8% x (125,000 - 115,084) = 4,768.10
    assert ca.tax(125000, JOINT) == 4768
    assert ca.tax(100000, SINGLE) == 5736 and ca.tax(100001, SINGLE) == 5739  # 3,201.97 + 9.3% x 27,277 = 5,738.73
    assert ny.state_tax(65000, 80000, SINGLE) == (3411, "tax_schedule")       # 600 + 5.5% x 51,100 = 3,410.50
    assert ny.city_tax(65000, SINGLE) == (2394, "tax_schedule")               # 1,813 + 3.876% x 15,000 = 2,394.40


def test_the_new_york_worksheets():
    # Worksheet 7, taxable 100,000, line 33 120,000: 100,000 x 6% = 6,000. Schedule: 4,271 + 6% x 19,350 = 5,432.
    # 568 x (120,000 - 107,650) / 50,000 = 568 x .2470 = 140.30. 5,432 + 140 = 5,572.
    assert ny.state_tax(100000, 120000, SINGLE) == (5572, "tax_worksheet")
    assert ny.state_tax(150000, 157650, SINGLE) == (9000, "tax_worksheet")  # from 157,650 the flat 6%
    # Worksheet 1 of a couple at 5.5%: 140,000 x 5.5% = 7,700; from 157,650.
    assert ny.state_tax(140000, 160000, JOINT) == (7700, "tax_worksheet")
    # Worksheet 2: taxable 200,000, line 33 220,000. 8,553 + 6% x 38,450 = 10,860; + 333; + 807 x min(58,450, 50,000)/50,000.
    assert ny.state_tax(200000, 220000, JOINT) == (12000, "tax_worksheet")  # which is 6% of the whole
    # Single, taxable 250,000, line 33 258,000: 12,356 + 6.85% x 34,600 = 14,726.10; 568; 1,831 x .8520 = 1,560.01
    assert ny.state_tax(250000, 258000, SINGLE) == (16854, "tax_worksheet")
    assert ny.state_tax(26000000, 26000001, HEAD) == (2834000, "tax_worksheet")  # 10.9% flat


# ── California ───────────────────────────────────────────────────────────────
def test_california_wages_alone():
    # 68,000 - 5,706 = 62,294. Table row 62,251-62,350 at 62,300: 1,987.41 + 8% x 4,758 = 2,368.05. Less 153 = 2,215.
    # Withheld 2,900: 685 back.
    done = california(given(w2("CA", "68000", "2900")))
    assert amounts(done) == {
        "7": 153, "11": 153, "12": 68000, "13": 68000, "15": 68000, "17": 68000, "18": 5706, "19": 62294, "31": 2368, "32": 153,
        "33": 2215, "35": 2215, "48": 2215, "64": 2215, "71": 2900, "78": 2900, "91": 0, "93": 2900, "95": 2900, "97": 685,
        "99": 685, "115": 685}
    assert outcome(done) == ("refund", 685) and done.computed.notes == []
    assert set(done.computed.boxes["form540"]) == {
        "filing_status.single", "31.tax_table", "91.no_use_tax_owed", "92.full_year_health_coverage"}
    assert done.computed.entries == {"form540": {"7.count": "1"}}


def test_california_couple_with_children_treasury_interest_and_use_tax():
    # Wages 100,000 + interest 1,000, of which 400 from the Treasury, + dividends 500, of which 100.50: 101,500 federal.
    # 400 + 100.50 = 501 rounded; 100,999 - 11,412 = 89,587. Row 89,551-89,650 at 89,600: 2,044.02 + 6% x 6,696 = 2,445.78.
    # Credits 306 + 2 x 475 = 1,256: 1,190. Withheld 1,000, use tax 60: 940 against 1,190 = 250 owed.
    facts = given(w2("CA", "100000", "1000"), ("1099-INT", {"1": "600", "3": "400"}), ("1099-DIV", {"1a": "500"}), status=JOINT, kids=2)
    done = california(facts, {"_2b": 1000, "_3b": 500}, us_dividends="100.50", use_tax="60.00", renter=True)
    got = amounts(done)
    assert [got[n] for n in ("13", "14", "17", "19", "31", "32", "33", "91", "95", "100", "111", "114")] == [
        101500, 501, 100999, 89587, 2446, 1256, 1190, 60, 940, 130, 130, 130]
    assert got["46"] == 120 and got["48"] == 1070  # 1,190 - 120 for renters: 1,070 - 940 = 130 owed
    assert amounts(done, "sched_ca_540") == {"1a_A": 100000, "1z_A": 100000, "2b_A": 1000, "2b_B": 501, "3b_A": 500, "B10_A": 101500,
                                             "B10_B": 501, "C27_A": 101500, "C27_B": 501}
    assert outcome(done) == ("owed", 130)


def test_california_use_tax_above_what_was_paid():
    # 5,000 of wages: no tax. Nothing withheld, use tax 30: line 94, and that is what is owed.
    got = amounts(california(given(w2("CA", "5000")), use_tax="30"))
    assert (got["94"], got["111"], got["114"]) == (30, 30, 30) and "100" not in got


def test_california_high_income():
    # 1,200,000 - 5,706 = 1,194,294. 72,219.84 + 12.3% x (1,194,294 - 742,953) = 72,219.84 + 55,514.94 = 127,734.78.
    # (1,200,000 - 252,203) / 2,500 = 379.1, so 380 x 6 is more than 153: no credit. 1% x 194,294 = 1,942.94.
    got = amounts(california(given(w2("CA", "1200000", "130000"))))
    assert (got["31"], got["32"], got["62"], got["64"]) == (127735, 0, 1943, 129678)


def test_california_credits_fade_out_in_steps():
    # 260,000 - 252,203 = 7,797 / 2,500 = 3.1, so 4 steps x 6 = 24 for the one exemption: 129.
    got = amounts(california(given(w2("CA", "260000"))))
    assert (got["11"], got["32"]) == (153, 129)
    # Head of household 380,000: 1,690 / 2,500 = 1 step. 153 - 6 = 147, and 2 x 475 - 2 x 6 = 938.
    assert amounts(california(given(w2("CA", "380000"), status=HEAD, kids=2)))["32"] == 147 + 938


@pytest.mark.parametrize("more,line_11,line_18", [
    ({}, 153, 5706),
    ({"birth_date": date(1961, 1, 1), "blind": True}, 459, 5706),  # born on January 1, 1961: 65 on December 31
    ({"birth_date": date(1961, 1, 2)}, 153, 5706),
    ({"claimed_as_dependent": True}, 0, 3450),                     # 3,000 + 450, above 1,350 and below 5,706
])
def test_california_exemptions(more, line_11, line_18):
    got = amounts(california(given(w2("CA", "3000"), **more)))
    assert (got["11"], got["18"]) == (line_11, line_18)


def test_california_renters_credit_ends_at_the_limit():
    assert amounts(california(given(w2("CA", "53994")), renter=True))["46"] == 60
    over = california(given(w2("CA", "53995")), renter=None)
    assert "46" not in amounts(over) and "renter" not in [q.id for q in over.questions]


# ── New York ─────────────────────────────────────────────────────────────────
def test_new_york_outside_the_cities():
    # 68,000 - 8,000 = 60,000. Row 60,000-60,050 at 60,025: 600 + 5.5% x 46,125 = 3,136.88. Withheld 3,000: 137 owed.
    done = new_york(given(w2("NY", "68000", "3000")))
    assert amounts(done) == {
        "1": 68000, "17": 68000, "19": 68000, "24": 68000, "32": 0, "33": 68000, "34": 8000, "35": 60000, "37": 60000, "38": 60000,
        "39": 3137, "43": 0, "44": 3137, "46": 3137, "58": 0, "59": 0, "61": 3137, "62": 3137, "72": 3000, "76": 3000, "80": 137}
    assert outcome(done) == ("owed", 137)
    assert {n.code for n in done.computed.notes} == {"state_it2_needed", "state_quarters_by_hand"}


def test_new_york_city_couple_with_two_children():
    # 30,000 - 16,050 - 2 x 1,000 = 11,950. State, row at 11,975: 4% = 479. Household credit at 30,000 (28,001-32,000), four
    # people: 20 + 3 x 5 = 35: 444. City at 11,975: 3.078% = 368.59; its credit ends at 22,500. 444 + 369 = 813.
    # School: 125, and 0.171% x 11,950 = 20.43. 125 + 20 + 400 + 300 = 845: 32 back.
    done = new_york(given(w2("NY", "30000", "400", _19="300", _20="nyc"), status=JOINT, kids=2), city="nyc")
    got = amounts(done)
    assert [got[n] for n in ("36", "38", "39", "40", "44", "47", "47a", "49", "54", "61", "69", "69a", "72", "73", "76", "77", "78b")] == [
        2000, 11950, 479, 35, 444, 11950, 369, 369, 369, 813, 125, 20, 400, 300, 845, 32, 32]
    assert done.computed.entries == {"it201": {"F_1_months_you_in_nyc": "12", "F_2_months_spouse_in_nyc": "12"}}
    left = next(n for n in done.computed.notes if n.code == "state_credits_left_out")
    assert left.params == {"credits": ["child", "child_care", "city_elimination"]}  # threshold for two: 46,350


def test_yonkers_surcharge_and_what_new_york_leaves_out():
    # 80,000 + 1,200 Treasury interest + 414(h) 3,000 - 1,200 - 5,000 of 6,000 saved for college = 78,000. - 8,000 = 70,000.
    # 600 + 5.5% x 56,100 = 3,685.50, so 3,686. Yonkers 16.75% = 617.41.
    facts = given(w2("NY", "80000", "3500", _19="600", _20="Yonkers"), ("1099-INT", {"3": "1200"}))
    done = new_york(facts, {"_2b": 1200}, city="yonkers", yonkers_work=None, retirement_414h="3000", college_savings="6000")
    got = amounts(done)
    assert [got[n] for n in ("21", "24", "28", "30", "33", "38", "39", "55", "61", "74", "76", "80")] == [
        3000, 84200, 1200, 5000, 78000, 70000, 3686, 617, 4303, 600, 4100, 203]
    assert "yonkers_work" not in [q.id for q in done.questions]


@pytest.mark.parametrize("wages,status,kids,state,city", [
    ("5000", SINGLE, 0, 75, 15), ("5001", SINGLE, 0, 60, 15), ("12500", SINGLE, 0, 45, 10), ("28000", SINGLE, 0, 20, 0), ("28001", SINGLE, 0, 0, 0),
    ("5000", JOINT, 0, 105, 60), ("22000", HEAD, 1, 70, 20), ("20000", JOINT, 6, 165, 120), ("32000", HEAD, 0, 20, 0), ("32001", JOINT, 3, 0, 0),
])
def test_household_credits(wages, status, kids, state, city):
    # Tables 1 and 2, 4 and 5. Eight people: 150 + 15 and 105 + 15.
    got = amounts(new_york(given(w2("NY", wages), status=status, kids=kids), city="nyc"))
    assert (got.get("40", 0), got.get("48", 0)) == (state, city)


def test_a_dependent_in_new_york_city_has_no_credits():
    got = amounts(new_york(given(w2("NY", "10000"), claimed_as_dependent=True), city="nyc"))
    assert got["34"] == 3100 and not {"40", "48", "69", "69a"} & got.keys()


def test_exemptions_above_the_income_leave_no_taxable_income():
    got = amounts(new_york(given(w2("NY", "17000", "50"), status=JOINT, kids=3)))  # 950 left, 3,000 for the children
    assert "37" not in got and "38" not in got and (got["39"], got["77"]) == (0, 50)


def test_school_credit_limits():
    # 21 + 0.228% x (242,000 - 12,000) = 545.40. Above 250,000 the fixed one ends, above 500,000 the other.
    def both(wages):
        got = amounts(new_york(given(w2("NY", wages)), city="nyc"))
        return got.get("69"), got.get("69a")
    assert both("250000") == (63, 545) and both("250001") == (None, 545) and both("500001") == (None, None)


# ── what is refused, and what is asked ───────────────────────────────────────
def test_nothing_answered_asks_and_gives_no_figure():
    for state, facts, work in (("CA", given(w2("CA", "50000")), ca.return_of), ("NY", given(w2("NY", "50000")), ny.return_of)):
        result = work(facts, federal(facts), {})
        assert result.computed is None and codes(result) == {"state_question_open"}
        assert {q.id for q in result.questions} <= set(QUESTIONS[state]) and all(p.kind == "missing" for p in result.problems)


@pytest.mark.parametrize("lines,code", [
    ({"_7a": -3000}, "state_income_not_covered"), ({"_8": 500}, "state_income_not_covered"), ({"_10": 200}, "state_income_not_covered"),
    ({"_2a": 90}, "state_income_not_covered"), ({"_4b": 1}, "state_income_not_covered"),
])
def test_other_income_is_refused(lines, code):
    for state, work in (("CA", california), ("NY", new_york)):
        assert code in codes(work(given(w2(state, "50000")), lines))


@pytest.mark.parametrize("boxes,code", [
    ({"15_state": "NJ"}, "state_w2_of_another_state"), ({"15_state": ""}, "state_w2_without_state"),
    ({"16": "48000"}, "state_wages_differ"), ({"16": ""}, "state_wages_missing"),
])
def test_a_w2_that_does_not_fit(boxes, code):
    for state, work in (("CA", california), ("NY", new_york)):
        kind, own = w2(state, "50000", "1000")
        assert codes(work(given((kind, {**own, **boxes})))) == {code}


@pytest.mark.parametrize("said,code", [
    ({"health_coverage": False}, "state_health_penalty_not_covered"), ({"state_items": ["registered_partner"]}, "state_item_not_covered"),
])
def test_california_refuses(said, code):
    assert codes(california(given(w2("CA", "50000")), **said)) == {code}


@pytest.mark.parametrize("said,code", [
    ({"city": "changed"}, "state_city_changed"), ({"yonkers_work": True}, "state_yonkers_work_not_covered"),
    ({"state_items": ["irc125"]}, "state_item_not_covered"),
])
def test_new_york_refuses(said, code):
    assert codes(new_york(given(w2("NY", "50000")), **said)) == {code}


def test_other_refusals():
    couple = given(w2("CA", "50000"), status=JOINT)
    assert codes(california(couple, both_residents=False)) == {"state_spouse_elsewhere"}
    assert codes(california(given(w2("CA", "50000"), status="married_filing_separately"))) >= {"state_filing_status_not_covered"}
    assert codes(california(given(w2("CA", "50000"), status=JOINT, **{"spouse.claimed_as_dependent": True}))) == {"state_claimed_not_covered"}
    fund = given(w2("CA", "50000"), ("1099-DIV", {"1a": "100"}))
    assert codes(california(fund, {"_3b": 100}, us_dividends="101")) == {"state_amount_too_high"}
    assert codes(new_york(given(w2("NY", "50000", _19="5", _20="Elsewhere")))) == {"state_local_tax_unclear"}


def test_what_the_w2_shows_against_the_answers():
    for label in ("414H 2400", "NY SDI 31.20; 414(h) 2400"):
        facts = given(w2("NY", "60000", "3000", _14a=label))
        assert codes(new_york(facts)) == {"state_414h_on_w2"}
        assert amounts(new_york(facts, retirement_414h="2400"))["21"] == 2400
    assert new_york(given(w2("NY", "60000", "3000", _14a="NY SDI 31.20"))).computed
    # Tax of a city somebody neither lives nor works in is credited, and said.
    for place in ("NYC", "Yonkers Nonres"):
        done = new_york(given(w2("NY", "60000", "3000", _19="250", _20=place)))
        assert amounts(done)["76"] == 3250 and "state_local_tax_elsewhere" in {n.code for n in done.computed.notes}
    at_home = new_york(given(w2("NY", "60000", "3000", _19="250", _20="NYC")), city="nyc")
    assert "state_local_tax_elsewhere" not in {n.code for n in at_home.computed.notes}


def test_the_real_property_credit_is_not_for_somebody_who_can_be_claimed():
    # 2025 Instructions for Form IT-214, p. 1: "You could not be claimed as a dependent on another taxpayer's federal ... return."
    for claimed in (False, True):
        done = new_york(given(w2("NY", "12000"), claimed_as_dependent=claimed))
        said = [c for n in done.computed.notes if n.code == "state_credits_left_out" for c in n.params["credits"]]
        assert ("real_property" in said) is not claimed


def test_every_figure_says_where_it_comes_from():
    facts = given(w2("NY", "150000", "9000", _19="4000", _20="NYC"), ("1099-INT", {"3": "400"}))
    for result in (new_york(facts, {"_2b": 400}, city="nyc", college_savings="500"),
                   california(given(w2("CA", "300000", "9000"), ("1099-INT", {"3": "400"})), {"_2b": 400}, use_tax="9")):
        for lines in result.computed.forms.values():
            for name, entry in lines.items():
                assert entry.source.op in {*OPS, *STATE_OPS}, name
                if entry.source.kind == "law":
                    assert entry.source.citations and all(c.url.startswith("https://www.") for c in entry.source.citations), name
                elif entry.amount:
                    assert entry.source.inputs or entry.source.citations, name


def test_on_top_of_a_worked_federal_return():
    # 85,000 + 1,700 interest, 1,200 of it from the Treasury: 85,500 - 5,706 = 79,794, row at 79,800:
    # 3,201.97 + 9.3% x 7,076 = 3,860.04. New York: 85,500 - 8,000 = 77,500: 600 + 5.5% x 63,600 = 4,098.
    for state, work, line, tax in (("CA", ca.return_of, "31", 3860), ("NY", ny.return_of, "39", 4098)):
        facts = given(w2(state, "85000", "4100"), ("1099-INT", {"1": "500", "3": "1200"}))
        assert amounts(work(facts, engine.compute_return(facts), {"CA": CA, "NY": NY}[state]))[line] == tax


# ── from a return on disk ────────────────────────────────────────────────────
TOLD = {"kind": "user_stated"}


def lived(*states, worked=None):
    spans = [{"state": s, "start": a, "end": b, "provenance": TOLD} for s, a, b in states]
    return Profile.model_validate({"state_footprint": {"2025": {
        "lived": spans, "worked": [{"state": s, "start": "2025-01-01", "end": "2025-12-31", "provenance": TOLD}
                                   for s in (worked if worked is not None else [states[0][0]])]}}})


ALL_YEAR = ("2025-01-01", "2025-12-31")


def problems(profile, facts=None, year=2025):
    result = state_returns(profile, FactsResult(facts=facts), {}, year)
    return {e.state: [p.code for p in e.result.problems] if e.result else None for e in result.states}


def test_which_states():
    assert not state_returns(Profile(), FactsResult(), {}, 2025).residence_known
    assert problems(lived(("CA", *ALL_YEAR))) == {"CA": ["state_federal_first"]}
    assert problems(lived(("IL", *ALL_YEAR))) == {"IL": ["state_not_covered"]}
    assert problems(lived(("TX", *ALL_YEAR))) == {"TX": None}
    assert problems(lived(("NY", "2025-01-01", "2025-06-30"), ("CA", "2025-07-01", "2025-12-31"), worked=["CA"])) == {
        "CA": ["state_part_of_year_not_covered"], "NY": ["state_part_of_year_not_covered"]}
    assert problems(lived(("NY", *ALL_YEAR), worked=["NJ"]))["NY"] == ["state_two_states_not_covered"]


def test_answers_are_kept_apart_and_one_at_a_time(tmp_path, monkeypatch):
    from taxfill_core.compute.states import returns

    facts = given(w2("CA", "68000", "2900"))
    monkeypatch.setattr(returns, "facts_from_workspace", lambda ws, today=None: FactsResult(facts=facts))
    ws = Workspace.open(tmp_path, 2025)
    ws.save_answers(profile=lived(("CA", *ALL_YEAR)), interview={}, expected_revision=None)
    before = ws.answers_revision()

    def say(question, value, revision=None):
        save_state_answer(ws, state="CA", question=question, value=value, revision=ws.states_revision() if revision is None else revision)

    for question, value in {"health_coverage": True, "use_tax": "$1,250", "paid_ahead": "0", "state_items": []}.items():
        say(question, value)
    assert load_state_answers(ws) == {"CA": {"health_coverage": True, "use_tax": "1250.00", "paid_ahead": "0.00", "state_items": []}}
    done = returns_from_workspace(ws).states[0].result
    assert done.computed.forms["form540"]["91"].amount == 1250 and ws.answers_revision() == before
    for question, value, code in (("renter", True, "question_not_available"), ("city", "nyc", "question_not_available"),
                                  ("use_tax", "-5", "answer_not_readable"), ("use_tax", "1.234,56", "answer_not_readable"),
                                  ("health_coverage", "yes", "answer_not_readable")):
        with pytest.raises(StateAnswerError) as exc:
            say(question, value)
        assert exc.value.code == code
    with pytest.raises(WorkspaceConflictError):
        say("use_tax", "1", revision="old")
    say("use_tax", None)
    assert "use_tax" not in load_state_answers(ws)["CA"] and returns_from_workspace(ws).states[0].result.computed is None
    ws.states_path.write_text('{"schema": 1, "answers": {"CA": {"use_tax": ["x"], "paid_ahead": "7.00"}, "XX": {"a": 1}}}')
    assert load_state_answers(ws) == {"CA": {"paid_ahead": "7.00"}}
