"""The resident_common scope on the forms of 2026: gifts without Schedule A, Schedule A, Schedule 1-A and the education
credits. Every expected figure is worked by hand beside it from the forms and the draft instructions. All data is invented."""
from datetime import date
from decimal import Decimal as D

import pytest
import test_compute_common as common
from test_compute_common import AOTC, APART, HEAD, HOME, JOINT, SEPARATE, WIDOW, amounts, asked, child, form, of, refused, some, w2

import hand_cases
from taxfill_core import calc
from taxfill_core.compute import credits, engine, household
from taxfill_core.compute.common import Work
from taxfill_core.compute.deductions import tentative_minimum_tax
from taxfill_core.compute_return import Residency, compute_return
from taxfill_core.schedule_a import work_schedule_a

NUMBER = {"ssn_valid_for_work": True}
ALL_MONEY = {"charity_not_cash": D(0), "charity_not_public": D(0)}
HOUSE = {"mortgage_fully_deductible": True, "mortgage_insurance_premiums": D(0), **ALL_MONEY}


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    hand_cases.read_the_law_once(monkeypatch)


def facts(*documents, payers=(), **said):
    given = common.facts(*documents, **said)
    named = [d.model_copy(update={"payer": p}) for d, p in zip(given.documents, payers)]
    return given.model_copy(update={"year": 2026, "documents": named or given.documents})


def computed(*documents, **said):
    done = compute_return(facts(*documents, **said))
    hand_cases.check_inputs(done)
    return done


def paid(**items):
    return {"itemizable_items": "some", "itemized_amounts": {k: D(v) for k, v in items.items()}}


def noted(done):
    """Beside what every return of 2026 says."""
    return [(n.code, n.params) for n in done.notes if n.code not in ("drafts_used", "work_authorization_not_answered", "main_home_not_answered")]


def step(done, name, line):
    found = done.forms[name][line].source
    return found.op, {f"{r.form}.{r.line}" if r.line else r.question or f"{r.document_id}.{r.box}" for r in found.inputs}


# ── gifts of money without Schedule A: Form 1040 line 12f ────────────────────
def test_a_couple_with_gifts_and_the_standard_deduction():
    # 100,000 - 32,200 - 2,000, the most on a joint return = 65,800. Row 65,800-65,850, middle 65,825: 2,480 + 12% x
    # (65,825 - 24,800) = 7,403.
    done = computed(w2("60000", "5000"), w2("40000", "3000", "spouse"), status=JOINT, **paid(charity=2500), **ALL_MONEY)
    assert some(done, "f1040", "12e", "12f", "14", "15", "16", "34") == (32200, 2000, 34200, 65800, 7403, 597)
    assert step(done, "f1040", "12f") == ("smaller_of", {
        "f1040.11b", *(f"taxpayer.{q}" for q in ("itemized_amounts", "charity_not_cash", "charity_not_public"))})
    assert list(done.forms) == ["f1040"] and noted(done) == []


@pytest.mark.parametrize("gifts,things,funds,counted", [
    (999, 0, 0, 999), (2500, 0, 0, 1000), (1400, 0, 600, 800), (1400, 500, 0, 900), (1400, 500, 600, 300),
    (1400, 1400, None, None), (1400, 500, 900, None),
])
def test_what_counts_as_a_gift_of_money(gifts, things, funds, counted):
    # IRC 170(p): in cash, to public charities, none to a donor-advised fund or a supporting organization, up to $1,000.
    done = computed(w2("60000", "5000"), **paid(charity=gifts), charity_not_cash=D(things),
                    charity_not_public=None if funds is None else D(funds))
    assert amounts(done).get("12f") == counted and amounts(done)["14"] == 16100 + (counted or 0)
    assert counted in (None, 1000) or step(done, "f1040", "12f")[0] == "entered"


def test_only_a_joint_return_has_the_larger_amount():
    most = engine.law(2026).charitable_contributions.nonitemizer.cap
    assert {status: most.for_status(status) for status in ("single", JOINT, APART, HEAD, WIDOW)} == {
        "single": 1000, JOINT: 2000, APART: 1000, HEAD: 1000, WIDOW: 1000}
    assert amounts(computed(w2("60000", "5000"), status=WIDOW, **paid(charity=2500), **ALL_MONEY))["12f"] == 1000


def test_the_gifts_are_asked_about_only_while_the_line_can_change():
    given = {"status": JOINT, **paid(charity=2500)}
    papers = w2("60000", "5000"), w2("40000", "3000", "spouse")
    assert asked(facts(*papers, **given)) == {("taxpayer", "charity_not_cash"), ("taxpayer", "charity_not_public")}
    assert amounts(computed(*papers, **given, charity_not_cash=D(2500))).get("12f") is None  # no money, so nothing to ask
    for wrong in ({"charity_not_cash": D(2501)}, {"charity_not_cash": D(2000), "charity_not_public": D(501)}):
        assert {code for code, _ in refused(facts(*papers, **given, **wrong))} >= {"facts_contradict"}
    # 2025 has no such line, and gifts far below the standard deduction ask nothing.
    assert "12f" not in amounts(compute_return(common.facts(*papers, **given)))


def test_gifts_above_60_percent_of_the_income():
    # IRC 170(b)(1)(G)(i): 60% x 1,500 = 900. The standard deduction of a dependent without earned income is 1,350.
    done = computed(form("1099-INT", b1="1500"), **paid(charity=1000), **ALL_MONEY, interest_adjustments=False,
                    claimed_as_dependent=True, claimed_on_another_return=True, claimant_has_to_file=True, **NUMBER,
                    main_home_in_us=True, eic_child_of_another=False)
    assert some(done, "f1040", "11b", "12e", "12f", "14", "15") == (1500, 1350, 900, 2250, 0)


def test_a_separate_return_beside_one_that_itemizes():
    # The standard deduction is zero. Schedule A: 800 - 0.5% x 68,000 = 460. Line 12f: 800.
    done = computed(w2("68000", "6800"), status=APART, **{**SEPARATE, "spouse_itemizes": True}, **paid(charity=800), **ALL_MONEY)
    assert some(done, "f1040", "12e", "12f", "14", "15") == (0, 800, 800, 67200) and "12b" in done.boxes["f1040"]
    assert "sched_a" not in done.forms


# ── Schedule A ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("tax,itemized", [(7000, None), (7550, None), (7551, 17101), (8000, 17550)])
def test_schedule_a_against_the_standard_deduction_with_line_12f(tax, itemized):
    # The gifts are 1,000 - 0.5% x 90,000 = 550 on Schedule A and 1,000 beside the standard deduction: Schedule A has to
    # come to more than 16,100 + 1,000 = 17,100.
    done = computed(w2("90000", "12000"), **paid(real_estate_tax=tax, mortgage_interest=9000, charity=1000), **HOUSE)
    assert some(done, "f1040", "12e", "12f", "14") == ((itemized, None, itemized) if itemized else (16100, 1000, 17100))
    assert ("sched_a" in done.forms) == bool(itemized)


def test_schedule_a_line_by_line():
    # Gifts 600 + 400 = 1,000, less 450. 8,000 + 9,000 + 550 = 17,550. Taxable 72,450; row 72,450-72,500, middle 72,475:
    # 5,800 + 22% x (72,475 - 50,400) = 10,656.50.
    done = computed(w2("90000", "12000"), **paid(real_estate_tax=8000, mortgage_interest=9000, charity=1000), **{
        **HOUSE, "charity_not_cash": D(400)})
    assert amounts(done, "sched_a") == {
        "5b": 8000, "5d": 8000, "5e": 8000, "7": 8000, "8a": 9000, "8e": 9000, "10": 9000, "11": 600, "12": 400, "15": 550,
        "18": 17550}
    assert some(done, "f1040", "12e", "15", "16") == (17550, 72450, 10657)
    assert step(done, "sched_a", "15") == ("gifts_floor", {"sched_a.11", "sched_a.12", "f1040.11b"})
    assert step(done, "sched_a", "18") == ("add", {"sched_a.7", "sched_a.10", "sched_a.15"})
    assert done.boxes["sched_a"] == ["18.not_limited"]


@pytest.mark.parametrize("status,income,lost", [
    ("single", 100000, "0"), ("single", 100001, "0.1"), (JOINT, 101000, "0.1"), (JOINT, 101001, "0.2"), (HEAD, 109000, "0.9"),
    (WIDOW, 109001, "1"), ("single", 500000, "1"), (APART, 50000, "0"), (APART, 50001, "0.1"), (APART, 50500, "0.1"),
    (APART, 50501, "0.2"), (APART, 54500, "0.9"), (APART, 54501, "1"),
])
def test_how_much_of_the_mortgage_insurance_the_income_takes(status, income, lost):
    # "You can't deduct your mortgage insurance premiums if the amount on ... line 11b, is more than $109,000 ($54,500 if
    # married filing separately)", and line 4 of the worksheet goes up to the next 1,000 (500): 1 for 10,000 (5,000).
    done = work_schedule_a(engine.law(2026), income, status, mortgage_insurance_premiums=1000, acquisition_debt_within_limit=True,
                           mortgage_all_for_home=True)
    assert done.lines.get("8d", 0) == 1000 - 1000 * D(lost)


@pytest.mark.parametrize("wages,status,counted,op", [
    ("100000", "single", 1200, "entered"),
    ("103500", "single", 720, "mortgage_insurance_phaseout"),  # 3,500 over, 4 steps: 1,200 - 40%
    ("52100", APART, 600, "mortgage_insurance_phaseout"),      # 2,100 over, 5 steps of 500: 1,200 - 50%
])
def test_mortgage_insurance(wages, status, counted, op):
    done = computed(w2(wages, "9000"), status=status, **(SEPARATE if status == APART else {}), **paid(
        real_estate_tax=5000, mortgage_interest=15000), **{**HOUSE, "mortgage_insurance_premiums": D(1200)})
    assert some(done, "sched_a", "8a", "8d", "8e", "10", "18") == (
        15000, counted, 15000 + counted, 15000 + counted, 20000 + counted)
    assert step(done, "sched_a", "8d")[0] == op


def test_mortgage_insurance_is_asked_about_only_while_some_of_it_counts():
    house = paid(real_estate_tax=5000, mortgage_interest=15000)
    said = {k: v for k, v in HOUSE.items() if k != "mortgage_insurance_premiums"}
    assert asked(facts(w2("109000", "9000"), **house, **said)) == {("taxpayer", "mortgage_insurance_premiums")}
    assert "8d" not in amounts(computed(w2("109001", "9000"), **house, **said), "sched_a")
    computed(w2("60000", "5000"), **paid(real_estate_tax=5000))  # no mortgage


def rich(wages, withheld="250000", owner="taxpayer", **more):
    """A Form W-2 over the Social Security wage base of 184,500: 11,439.00."""
    return w2(wages, withheld, owner, b3="184500", b4="11439", **more)


def test_the_cut_in_the_highest_bracket():
    # State and local tax: 40,400 - 30% x (700,000 - 505,000), but never below 10,000. Gifts 63,500 - 0.5% x 700,000 =
    # 60,000. 10,000 + 30,000 + 60,000 = 100,000. Worksheet: 700,000 - 640,600 = 59,400 is the smaller; x 5.4% = 3,207.60.
    # Taxable 700,000 - 96,792 = 603,208: 58,448 + 35% x (603,208 - 256,225) = 179,892.05.
    done = computed(rich("700000"), **paid(real_estate_tax=30000, mortgage_interest=30000, charity=63500), **HOUSE, **NUMBER)
    assert some(done, "sched_a", "5e", "10", "11", "15", "18") == (10000, 30000, 63500, 60000, 96792)
    assert some(done, "f1040", "12e", "15", "16") == (96792, 603208, 179892)
    assert step(done, "sched_a", "18") == ("itemized_deductions", {"sched_a.7", "sched_a.10", "sched_a.15", "f1040.11b"})
    assert done.boxes["sched_a"] == ["18.may_be_limited"]


def test_the_box_beside_the_total():
    # "Is the amount on Form 1040 or 1040-SR, line 11b, minus the amounts on lines 13a and 13b of that form, more than
    # $384,350?" 384,351 is, and still far from the 640,600 of the worksheet.
    house = {**paid(real_estate_tax=30000, mortgage_interest=10000), **HOUSE, **NUMBER}
    for wages, box in (("384350", "18.not_limited"), ("384351", "18.may_be_limited")):
        done = computed(rich(wages), **house)
        assert done.boxes["sched_a"] == [box] and step(done, "sched_a", "18")[0] == "add"
    # A couple with overtime of 25,000: 25,000 - 100 x 90 = 16,000 on Schedule 1-A, and 390,000 - 16,000 = 374,000.
    done = computed(rich("390000", b12a="TT 25000"), status=JOINT, **house, **{"spouse.ssn_valid_for_work": True})
    assert amounts(done)["13a"] == 16000 and done.boxes["sched_a"] == ["18.not_limited"]


@pytest.mark.parametrize("status,start", [("single", 640600), (HEAD, 640600), (JOINT, 768700), (WIDOW, 768700), (APART, 384350)])
def test_nothing_of_schedule_1a_is_left_where_the_cut_begins(status, start):
    # ``deductions._itemize`` works the cut before Schedule 1-A, whose total the worksheet would take off first.
    more = {} if status == APART else {
        "qualified_tips": D(25000), "qualified_overtime": D(25000), "seniors_qualifying": 2 if status == JOINT else 1}
    assert calc.schedule_1a_deductions(start, status, 2026, car_loan_interest=D(10000), **more).total_deduction == 0
    below, at, above = (calc.tax_from_taxable_income(start + x, status, 2026).exact_tax for x in (-1000, 0, 1000))
    assert (at - below, above - at) == (350, 370)


# ── Schedule 1-A: tips and overtime as Form W-2 shows them ───────────────────
WAITS = {"b7": "20000", "b14b": "102"}  # tips in box 7, and an occupation of the list


def test_schedule_1a():
    # The figures of the 2025 test. MAGI 160,000 is 10,000 over: 1,000 off each. Tips 18,000.40 -> 18,000 -> 17,000. Overtime
    # 13,000.40, at most 12,500 -> 11,500. Car loan 1,200 less 60 x 200: nothing. Taxable 160,000 - 16,100 - 28,500 =
    # 115,400: 17,966 + 24% x (115,400 - 105,700) = 20,294.
    done = computed(w2("160000", "30000", **WAITS, b12a="TP 18000.40", b12b="TT 13000.40"), other_items=["car_loan_interest"],
                    qualified_tips=D("18000.40"), car_loan_interest=D(1200), **NUMBER, payers=("Example Diner",))
    assert {k: v for k, v in amounts(done, "sched_1a").items() if not k.startswith(("28", "3"))} == {
        "1": 160000, "4a.iii": 18000, "4a.iv": 0, "4a.v": 18000, "5": 18000, "8": 18000, "9": 18000, "10": 160000, "11": 150000,
        "12": 10000, "13": 10, "14": 1000, "15": 17000, "16a.iii": 13000, "17": 13000, "20": 13000, "21": 12500, "22": 160000,
        "23": 150000, "24": 10000, "25": 10, "26": 1000, "27": 11500, "44": 28500}
    assert some(done, "f1040", "13a", "15", "16") == (28500, 115400, 20294)
    assert done.entries["sched_1a"] == {"4a.i": "Example Diner", "16a.i": "Example Diner"}
    assert step(done, "sched_1a", "4a.iii") == ("entered", {"taxpayer.qualified_tips", "d0.12a"})
    assert step(done, "sched_1a", "16a.iii") == ("sum_boxes", {"d0.12b"})
    assert noted(done) == [("employer_number_needed", {"form": "sched_1a", "lines": ["4a.ii", "16a.ii"]})]


def test_a_line_for_each_employer():
    # Two Forms W-2 of one employer are one line: 1,000.40 + 500.40 = 1,500.80. The couple shares lines 16a to 16e.
    papers = [w2("30000", "2000", b12a="TT 1000.40"), w2("10000", "900", b12a="TT 500.40"), w2("9000", "500", b12c="TT 200.60"),
              w2("20000", "1500", "spouse", b12a="TT 300")]
    said = {"status": JOINT, **common.NUMBERS, "payers": ("Example Mill", "EXAMPLE MILL ", "Example Farm", "Example Mill")}
    done = computed(*papers, **said)
    assert some(done, "sched_1a", "16a.iii", "16b.iii", "16c.iii", "16d.iii", "17", "27", "44") == (
        1501, 201, 300, None, 2002, 2002, 2002)
    assert done.entries["sched_1a"] == {"16a.i": "Example Mill", "16b.i": "Example Farm", "16c.i": "Example Mill"}
    # A name nobody typed is open too.
    done = computed(*papers, **said | {"payers": ("Example Mill", "Example Mill", "", "Example Mill")})
    assert noted(done)[-1][1]["lines"] == ["16a.ii", "16b.i", "16b.ii", "16c.ii"]
    # The spouse has no number that is valid for work.
    done = computed(*papers, **said | {"spouse.ssn_valid_for_work": False})
    assert some(done, "sched_1a", "16b.iii", "16c.iii", "17") == (201, None, 1702)


def test_five_lines_and_no_more():
    papers = [w2("9000", "500", b12a="TT 100") for _ in range(6)]
    assert amounts(computed(*papers[:5], **NUMBER), "sched_1a")["17"] == 500
    assert refused(facts(*papers, **NUMBER)) == [("too_many_employers_not_covered", {"item": "overtime_pay"})]


def test_only_the_person_knows_which_tips_count():
    # Code TP is every tip. One employer: line 4a has what the person says. Two: only the total is known.
    one, two = w2("30000", "2000", b7="1000", b12a="TP 1000", b14b="102"), w2("9000", "500", b7="500.60", b12a="TP 500.60", b14b="102")
    assert asked(facts(one, two, **NUMBER)) == {("taxpayer", "qualified_tips")}
    done = computed(one, qualified_tips=D(800), **NUMBER)
    assert some(done, "sched_1a", "4a.iii", "4a.v", "5", "15") == (800, 800, 800, 800)
    done = computed(one, two, qualified_tips=D("1500.60"), **NUMBER)
    assert some(done, "sched_1a", "4a.v", "4b.v", "5") == (1000, 501, 1501)
    done = computed(one, two, qualified_tips=D(1200), **NUMBER)
    assert some(done, "sched_1a", "4a.v", "4b.v", "5", "8", "15") == (None, None, 1200, 1200, 1200)
    assert noted(done) == [("tips_by_employer_needed", {})]
    assert amounts(computed(one, qualified_tips=D(0), **NUMBER)).get("13a") is None
    assert refused(facts(one, qualified_tips=D(1001), **NUMBER)) == [
        ("tips_beyond_code_tp_not_covered", {"person": "taxpayer"})]


def test_an_occupation_that_is_not_on_the_list():
    # "If any tips were received in a nonqualifying occupation, then '000' must be input as one of the occupation code(s)."
    done = computed(w2("30000", "2000", b7="1000", b12a="TP 1000", b14b="000"), **NUMBER)
    assert "sched_1a" not in done.forms and noted(done) == [("tips_occupation_not_listed", {"person": "taxpayer"})]
    assert asked(facts(w2("30000", "2000", b7="1000", b12a="TP 1000", b14b="102, 000"), **NUMBER)) == {
        ("taxpayer", "qualified_tips")}


@pytest.mark.parametrize("boxes,said,note", [
    ({"b7": "1000"}, {}, "tips_not_on_the_w2"), ({}, {"other_items": ["tip_income"]}, "tips_not_on_the_w2"),
    ({"b14a": "FLSA overtime premium 1,200.00"}, {}, "overtime_not_on_the_w2"),
    ({}, {"other_items": ["overtime_pay"]}, "overtime_not_on_the_w2"),
])
def test_what_the_w2_does_not_show_does_not_count(boxes, said, note):
    # IRC 224(a) and 225(a): "included on statements furnished to the individual". So nobody is asked for an amount.
    done = computed(w2("60000", "6000", **boxes), **NUMBER, **said)
    assert "sched_1a" not in done.forms and noted(done) == [(note, {})]


def test_who_gets_nothing_for_tips_and_overtime():
    paper = w2("60000", "6000", b7="1000", b12a="TP 1000", b12b="TT 500", b14b="102")
    done = computed(paper, status=APART, **SEPARATE)
    assert "sched_1a" not in done.forms and noted(done) == [("tips_and_overtime_not_on_separate_return", {})]
    assert "sched_1a" not in computed(paper, qualified_tips=D(1000), ssn_valid_for_work=False).forms
    # Overtime 5,000 - 100 x 126 at 276,000. The 12,500 are gone at 275,000.
    assert "sched_1a" not in computed(rich("276000", "60000", b12a="TT 5000"), **NUMBER).forms


def test_the_boxes_beside_the_car():
    # MAGI 102,001: 2.001 -> 3 x 200 = 600 off 3,000.
    done = computed(w2("102001", "15000"), other_items=["car_loan_interest"], car_loan_interest=D(3000))
    assert some(done, "sched_1a", "28a.iii", "29", "30", "33", "34", "35", "36", "44") == (
        3000, 3000, 3000, 2001, 3, 600, 2400, 2400)
    # "on a loan for a new car that was assembled in the US": both questions of line 28a are answered with that.
    assert done.boxes["sched_1a"] == ["28a.original_use.yes", "28a.us_final_assembly.yes"]
    assert noted(done) == [("vehicle_number_needed", {})]


# ── education credits: IRC 25A(g)(1) from 2026 on ────────────────────────────
SCHOOL = {"other_items": ["education_costs"], "credits_disallowed_before": False}


def test_an_education_credit_needs_a_number_valid_for_work():
    said = {**SCHOOL, "education_expenses": D(4000), **AOTC}
    done = computed(w2("60000", "5000"), **said, **NUMBER)
    assert some(done, "f8863", "1", "8", "9") == (2500, 1000, 1500) and amounts(done)["29"] == 1000
    done = computed(w2("60000", "5000"), **said, ssn_valid_for_work=False)
    assert "f8863" not in done.forms and "29" not in amounts(done)
    assert noted(done) == [("education_credits_need_a_work_number", {})]
    # 2025: an ITIN was enough.
    assert amounts(compute_return(common.facts(w2("60000", "5000"), **said, ssn_valid_for_work=False)))["29"] == 1000


def test_one_number_is_enough_for_a_couple():
    said = {"status": JOINT, **SCHOOL, "education_expenses": D(4000), **AOTC, "spouse.education_expenses": D(0)}
    papers = w2("60000", "3000"), w2("30000", "1000", "spouse")
    for mine, other, credit in ((False, True, 1000), (True, False, 1000), (False, False, None)):
        done = computed(*papers, **said, **{"ssn_valid_for_work": mine, "spouse.ssn_valid_for_work": other})
        assert amounts(done).get("29") == credit


def test_a_student_who_is_a_dependent_needs_one_too():
    # Two students with 4,000 each: 2,500 each in 2025, and only the one with the number in 2026.
    students = [child(date(2005, 5, 5)), child(date(2005, 5, 5), has_ssn=False)]
    said = {"kids": students, **SCHOOL, "education_expenses": D(0), **NUMBER, **of("each", 2, **{
        **HOME, **AOTC, "full_time_student": True, "education_expenses": D(4000)}), "dependent_2.has_itin_or_atin": True}
    done = computed(w2("70000", "5000"), status=WIDOW, **said)
    assert amounts(done, "f8863")["1"] == 2500 and "f8863_2" not in done.forms
    assert ("student_needs_a_work_number", {"person": "dependent_2"}) in noted(done)
    before = compute_return(common.facts(w2("70000", "5000"), status=WIDOW, **said))
    assert amounts(before, "f8863")["1"] == 5000


# ── the boxes of a dependent ─────────────────────────────────────────────────
def test_a_home_in_the_us_is_ticked_when_it_is_known():
    # Row (5): "And in the U.S." Only the earned income credit needs it, so an income above that credit asks nothing.
    said = {"kids": [child()], **of("each", 1, **HOME), **common.NUMBERS}
    done = computed(w2("90000", "5000"), status=JOINT, **said)
    assert [b for b in done.boxes["f1040"] if b.startswith("dependent_1.")] == [
        "dependent_1.lived_with_you", "dependent_1.child_tax_credit"]
    for answer, ticked in ((True, True), (False, False)):
        done = computed(w2("90000", "5000"), status=JOINT, **said, **{"dependent_1.lived_with_you_in_us": answer})
        assert ("dependent_1.lived_with_you_in_us" in done.boxes["f1040"]) == ticked


# ── what else has another amount in 2026 ─────────────────────────────────────
INTEREST = {"interest_adjustments": False, "foreign_trust": False}


@pytest.mark.parametrize("year,income", [(2025, "11a"), (2026, "11b")])
def test_the_child_credits_write_a_form_1040nr_too(year, income):
    """Residents of Canada and Mexico have them. Line 27 of a Form 1040-NR is no earned income credit, so Schedule 8812 line 24
    takes nothing from it, and the form has no box for a home in the United States or for a student."""
    kids = [child(name=name) for name in "ABC"] + [child(date(2006, 5, 5), name="D")]
    given = common.facts(w2("4000"), kids=kids, credits_disallowed_before=False, **NUMBER,
                         **of("each", 4, **HOME, lived_with_you_in_us=False), **{"dependent_4.full_time_student": True})
    w = Work(given.model_copy(update={"year": year, "form": "1040-NR"}))
    for name, amount in (("1z", 4000), ("child_credit_income", 4000), ("18", 0)):
        w.s.put("f1040nr", name, amount, "document", "sum_boxes")
    members = household.dependents(w)
    credits.child_credit(w, members)
    credits.additional_child_credit(w, w.facts.documents)
    household.tick_dependents(w, members)
    # 3 x 2,200 + 500 = 7,100, no tax. 3 x 1,700 = 5,100 at most; 15% x (4,000 - 2,500) = 225; Social Security and Medicare
    # tax 248 + 58 = 306, less line 24, and 306 is more than 225.
    found = {k: v.amount for k, v in w.s.forms["sched_8812"].items()}
    assert [found[n] for n in ("1", "5", "7", "12", "14", "16a", "17", "20", "21", "24", "26", "27")] == [
        4000, 6600, 500, 7100, 0, 7100, 5100, 225, 306, 0, 306, 306]
    assert {k: v.amount for k, v in w.s.forms["f1040nr"].items()} == {"1z": 4000, income: 4000, "18": 0, "28": 306}
    assert w.s.boxes["f1040nr"] == [f"dependent_{i}.{name}" for i in range(1, 5) for name in (
        "lived_with_you", "credit_for_other_dependents" if i == 4 else "child_tax_credit")]
    assert w.check.problems == [] and "f1040" not in w.s.forms


def test_the_care_credit():
    # 50% less a point for each 2,000 begun over 15,000, not below 35%; then for a couple a point for each 4,000 begun over
    # 150,000: 10,000 over is three, 32%. Two children, at most 6,000: 1,920. Single from 75,000 by 2,000: 80,000 is 32% too.
    kid = {"kids": [child(), child()], "child_care": True, **common.NUMBERS, **of("each", 2, **HOME, care_expenses=D(4000), care_paid_to_family=D(0))}
    done = computed(w2("90000", "9000"), w2("70000", "7000", "spouse"), status=JOINT, **kid)
    assert some(done, "f2441", "6", "7", "9a", "11") == (6000, 160000, 1920, 1920)
    done = computed(w2("80000", "9000"), status=WIDOW, **kid, citizen_or_qualified_alien=True)
    assert amounts(done, "f2441")["9a"] == 1920
    # Paid by the employer: 7,500 are free of tax.
    one = {**kid, "kids": [child()], "dependent_1.care_expenses": D(9000), "dependent_1.care_paid_to_family": D(0), **common.NO_HELP}
    one = {k: v for k, v in one.items() if not k.startswith("dependent_2")}
    done = computed(w2("90000", "9000", b10="7500"), w2("70000", "7000", "spouse"), status=JOINT, **one)
    assert some(done, "f2441", "12", "25", "26", "11") == (7500, 7500, 0, None) and "1e" not in amounts(done)
    assert ("care_benefits_over_limit_not_covered", {"person": "taxpayer"}) in refused(
        facts(w2("90000", "9000", b10="7500.01"), w2("70000", "7000", "spouse"), status=JOINT, **one))


def test_a_treaty_exemption_of_a_resident():
    # 31,000 - 5,000 (Article 20(c) of the treaty with China) = 26,000; less 16,100 is 9,900. Row 9,900-9,950, middle 9,925:
    # 992.50 -> 993. With 1,500 given to charities 1,000 more comes off: 8,900, middle 8,925, 892.50 -> 893.
    student = Residency(status="resident", country="China", statuses_in_year=["F-1"])
    for given, last, tax in (({}, 9900, 993), ({**paid(charity=1500), **ALL_MONEY}, 8900, 893)):
        done = compute_return(facts(w2("31000", "1900"), treaty_exemption="claim", **given).model_copy(update={"residency": student}))
        assert some(done, "f1040", "1z", "8", "11b", "12f", "15", "16", "34") == (
            31000, -5000, 26000, 1000 if given else None, last, tax, 1900 - tax)
        assert done.entries == {"sched_1": {"8z.type": "Exempt income, China, Article 20(c)"}}


def test_student_loan_interest_of_a_couple():
    # 2,500 x (190,000 - 175,000) / 30,000 = 1,250 is taken off.
    done = computed(w2("190000", "20000"), form("1098-E", b1="2600"), status=JOINT)
    assert some(done, "sched_1", "21", "26") == (1250, 1250) and amounts(done)["11a"] == 188750


def test_net_investment_income_tax_has_another_line():
    # 190,000 + 20,000 = 210,000, 10,000 over: 380 on Schedule 2 line 6, in Section A, which the refundable credits can offset.
    done = computed(w2("190000", "30000", b3="184500", b4="11439"), form("1099-INT", b1="20000"), **INTEREST)
    assert amounts(done, "sched_2") == {"6": 380, "15": 380, "21": 380} and some(done, "f1040", "23") == (380,)


def test_too_much_investment_income_for_the_earned_income_credit():
    said = {"kids": [child()], **of("each", 1, **HOME, lived_with_you_in_us=True), **common.NUMBERS, **common.EIC,
            **INTEREST, "citizen_or_qualified_alien": True, "married_at_year_end": False, "unlisted_child": False}
    for interest, there in (("12200", True), ("12201", False)):
        done = computed(w2("15000", "0"), form("1099-INT", b1=interest), status=HEAD, **said)
        assert ("27a" in amounts(done)) == there


def test_the_minimum_tax():
    # Single: 90,100 - 50% x (600,000 - 500,000) = 40,100; 559,900 x 28% - 4,890 = 151,882.
    law = engine.law(2026)
    assert tentative_minimum_tax(
        law.credits.alternative_minimum_tax, law.tax.capital_gains_brackets, "single", 600000, 0, 580000) == 151882


def test_the_savers_credit():
    # Single: AGI at most 40,250.
    assert refused(facts(w2("40250", "3000", b12a="D 500"), full_time_student=False)) == [("savers_credit_may_be_due", {})]
    computed(w2("40251", "3000", b12a="D 500"), full_time_student=False)
