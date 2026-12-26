"""The scope resident_w2, and what every scope shares, on the forms of 2026. Every expected figure is worked by hand beside
it from the Form 1040, the schedules and Form 8959 of 2026 and read in the printed tables (Publication 1040 (2026)). All
data is invented."""
from datetime import date
from decimal import Decimal

import pytest
import test_compute_common as common
from test_compute_return import EIC, MAIN_HOME, amounts, asked, codes, noted, only_resident_w2, refused  # noqa: F401 - a fixture
from test_compute_return import facts as facts_of_2025

import hand_cases
from taxfill_core import calc
from taxfill_core.benefit_status import refunded_part
from taxfill_core.compute_return import FactDocument, compute_return

BENEFIT, WORK = "citizen_or_qualified_alien", "citizen_or_work_authorized"
NOT_ANSWERED = ("work_authorization_not_answered", {"questions": [f"taxpayer.{WORK}"]})


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    hand_cases.read_the_law_once(monkeypatch)


def facts(*w2s, **said):
    return facts_of_2025(*w2s, **said).model_copy(update={"year": 2026})


def computed(*w2s, **said):
    done = compute_return(facts(*w2s, **said))
    hand_cases.check_inputs(done)
    return done


# ── the forms ────────────────────────────────────────────────────────────────
def test_68000_of_wages_whole_form():
    # 68,000 - 16,100 = 51,900. Tax Table row 51,900-51,950, single: 6,136. Withheld 6,800: 664 back.
    done = computed(("68000.00", "6800.00"))
    assert amounts(done) == {
        "1a": 68000, "1z": 68000, "9": 68000, "11a": 68000, "11b": 68000, "12e": 16100, "14": 16100, "15": 51900,
        "16": 6136, "18": 6136, "22": 6136, "24a": 6136, "24c": 6136, "25a": 6800, "25d": 6800, "33": 6800, "34": 664,
        "35a": 664}
    assert (done.outcome.kind, done.outcome.amount, done.scope_id) == ("refund", 664, "resident_w2")
    assert list(done.forms) == ["f1040"] and done.boxes == {"f1040": ["filing_status.single", "digital_assets.no"]}
    # The instructions for line 1a are a draft. Nothing of 2025 is.
    assert noted(done) == [NOT_ANSWERED, MAIN_HOME, ("drafts_used", {"forms": ["f1040"]})]
    assert noted(compute_return(facts_of_2025(("68000.00", "6800.00")))) == [MAIN_HOME]


def test_two_employers_over_every_threshold():
    # Line 1a 260,000; taxable 243,900. 41,024 on 201,775 + 32% x 42,125 = 41,024 + 13,480 = 54,504.
    # Form 8959: (260,000 - 200,000) x 0.9% = 540 on lines 7 and 12, and none of it on line 18. Medicare withheld 2,175 +
    # 1,595 + code N 3.00 = 3,773; 260,000 x 1.45% = 3,770; the other 3 is on lines 22 and 24, Form 1040 line 25c.
    # Schedule 2, Section B: 17b 540, 17c 12.40 + 3.00 = 15.40 -> 15, so 17d, 20 and 21 are 555. Total tax 55,059.
    # Schedule 3 line 11: 9,300 + 6,820 - 11,439.00 = 4,681. Payments 50,000 + 3 + 4,681 = 54,684. Owed 375.
    done = computed(
        {"1": "150000", "2": "30000", "3": "150000", "4": "9300", "5": "150000", "6": "2175", "12a": "D 20000"},
        {"1": "110000", "2": "20000", "3": "110000", "4": "6820", "5": "110000", "6": "1595", "12a": "M 12.40",
         "12b": "N 3.00"})
    top = amounts(done)
    assert {k: top[k] for k in ("15", "16", "23", "24a", "24c", "25a", "25c", "25d", "31", "32a", "32c", "33", "37")} == {
        "15": 243900, "16": 54504, "23": 555, "24a": 55059, "24c": 55059, "25a": 50000, "25c": 3, "25d": 50003, "31": 4681,
        "32a": 4681, "32c": 4681, "33": 54684, "37": 375}
    assert amounts(done, "sched_2") == {"17b": 540, "17c": 15, "17d": 555, "20": 555, "21": 555}
    assert amounts(done, "sched_3") == {"11": 4681, "15": 4681}
    assert amounts(done, "f8959") == {
        "1": 260000, "4": 260000, "5": 200000, "6": 60000, "7": 540, "12": 540, "19": 3773, "20": 260000, "21": 3770,
        "22": 3, "24": 3}
    assert "sched_3a" not in done.forms  # tax that was withheld twice is no credit


def test_65_with_a_number_valid_for_work_takes_schedule_1a():
    # MAGI 80,000 - 75,000 = 5,000 x 6% = 300; 6,000 - 300 = 5,700. Standard deduction 16,100 + 2,050 = 18,150. Taxable
    # 80,000 - 18,150 - 5,700 = 56,150: row 56,150-56,200, single: 7,071.
    done = computed(("80000", "7071"), birth_date=date(1962, 1, 1), ssn_valid_for_work=True)
    assert amounts(done, "sched_1a") == {
        "1": 80000, "3": 80000, "37": 80000, "38": 75000, "39": 5000, "40": 300, "41": 5700, "42a": 5700, "43": 5700, "44": 5700}
    assert (amounts(done)["13a"], amounts(done)["14"], amounts(done)["16"]) == (5700, 23850, 7071)
    assert done.outcome.kind == "even" and "12d.you_born_before_jan_2_1962" in done.boxes["f1040"]
    # Born a day later: 65 only on January 2, 2027.
    assert amounts(computed(("80000", "7071"), birth_date=date(1962, 1, 2)))["12e"] == 16100


def test_the_minimum_tax_never_reaches_wages_with_the_standard_deduction():
    # As in 2025, with the figures of the 2026 Form 6251 for single: exemption 90,100 less 50% of AMTI over 500,000; 26% to
    # 244,500, then 28%.
    for wages in range(16500, 3_000_000, 7000):
        base = wages - max(0, 90100 - max(0, wages - 500000) * 0.5)
        minimum = 0 if base <= 0 else 0.26 * base if base <= 244500 else 0.28 * base - 0.02 * 244500
        assert minimum < calc.tax_from_taxable_income(wages - 16100, "single", 2026).tax + 1, wages


# ── who is paid the credit: Schedule 3-A ─────────────────────────────────────
@pytest.mark.parametrize("qualified", [True, False])
@pytest.mark.parametrize("wages,boxes,credit,tax,on_wages,benefit", [
    # EIC Table without a child; Tax Table on the wages less 16,100; Schedule 2 line 20; the credit less the income tax
    ("9000", {}, 664, 0, 0, 664),
    # 558.00 and 130.50 were due on the wages, and 5.00 and 1.17 of it could not be withheld. No credit is offset against it.
    ("9000", {"3": "9000", "4": "553", "5": "9000", "6": "129.33", "12a": "A 5.00", "12b": "B 1.17"}, 664, 0, 6, 664),
    ("17000", {}, 192, 91, 0, 101),
    ("18000", {}, 116, 191, 0, 0),
])
def test_the_part_of_the_credit_that_is_a_federal_public_benefit(wages, boxes, credit, tax, on_wages, benefit, qualified):
    done = computed({"1": wages, "2": "100", **boxes}, **EIC, **{BENEFIT: qualified})
    held_back = 0 if qualified else benefit
    top, schedule = amounts(done), amounts(done, "sched_3a")
    assert (top["27a"], top["32a"], top["32b"], top["32c"], top["24a"]) == (
        credit, credit, held_back, credit - held_back, tax + on_wages)
    lines = {"1a": credit, "1b": 0, "2": credit, "3": tax + on_wages, "4": on_wages, "5": tax, "6": benefit}
    assert schedule == ({**lines, "8": held_back} if benefit else lines)
    assert done.boxes["sched_3a"] == (["6.yes", "7.yes", f"8.{'yes' if qualified else 'no'}"] if benefit else ["6.no"])
    assert done.outcome.amount == 100 + credit - held_back - tax - on_wages and done.outcome.kind == "refund"
    # benefit_status.py has the same rule for the estimate.
    assert refunded_part(credit, tax + on_wages, on_wages) == benefit
    told = [("federal_public_benefit_not_paid", {"amount": held_back})] if held_back else []
    assert noted(done)[:-1] == [NOT_ANSWERED, *told]
    assert noted(done)[-1] == ("drafts_used", {"forms": ["f1040", *(["sched_2"] if on_wages else []), "sched_3a"]})


def test_the_answer_is_needed_only_when_a_part_is_paid_out():
    question = {"question": BENEFIT, "person": "taxpayer"}
    assert refused(facts(("9000", "100"), **EIC)) == [("question_open", question)]
    # "I don't know" gives no figure, and the reason names the amount that it decides.
    assert refused(facts(("9000", "100"), **EIC, unknown=[BENEFIT])) == [
        ("question_unknown", question), ("federal_public_benefit_undecided", {"amount": 664})]
    # While something else is open the amount can still change, so this waits, in the wider scope too.
    for documents in ((), (FactDocument(id="i", kind="1099-INT", payer="Example Bank", boxes={"1": "60"}),)):
        for unknown in ((), (BENEFIT,)):
            given = facts(("9000", "100"), **{**EIC, "eic_disallowed_before": None}, documents=documents, unknown=unknown)
            assert codes(given) == {"question_open"}
            assert asked(given) == {"eic_disallowed_before", *(["interest_adjustments"] if documents else [])}
    for unknown in ((), (BENEFIT,)):
        assert computed(("18000", "100"), **EIC, unknown=unknown).outcome.amount == 25  # 100 + 116 - 191
    assert computed(("9000", "100"), **{**EIC, "main_home_in_us": False}).outcome.amount == 100  # no credit at all
    # 2025 has no such schedule, and its answers are as they were.
    assert compute_return(facts_of_2025(("9000", "100"), **EIC)).outcome.amount == 749


# ── the question on page 1 ───────────────────────────────────────────────────
@pytest.mark.parametrize("said,box", [(True, "yes"), (False, "no")])
def test_the_work_question_changes_no_amount(said, box):
    done = computed(("68000", "6800"), main_home_in_us=True, **{WORK: said})
    assert [name for name in done.boxes["f1040"] if name.startswith(WORK)] == [f"{WORK}.you.{box}"]
    assert done.outcome.amount == 664 and [code for code, _ in noted(done)] == ["drafts_used"]


def test_the_work_question_may_stay_open():
    for given in (facts(("68000", "6800")), facts(("68000", "6800"), unknown=[WORK])):
        assert noted(compute_return(given))[0] == NOT_ANSWERED
    old = compute_return(facts_of_2025(("68000", "6800"), main_home_in_us=True, **{WORK: False}))  # the form of 2025 does not ask
    assert old.notes == [] and not any(name.startswith(WORK) for name in old.boxes["f1040"])


# ── Form W-2 ─────────────────────────────────────────────────────────────────
def test_what_an_employer_pays_into_a_trump_account():
    # Code TA: up to 2,500 a year is no income, for all employers together. More would be, on line 1h.
    assert computed({"1": "68000", "2": "6800", "12a": "TA 2500.00"}).outcome.amount == 664
    two = [{"1": "34000", "2": "3400", "12a": "TA 1500"}, {"1": "34000", "2": "3400", "12a": "TA 1000"}]
    assert computed(*two).outcome.amount == 664
    two[1]["12a"] = "TA 1000.01"
    assert refused(facts(*two)) == [("trump_account_contributions_over_limit", {})]
    assert refused(facts({"1": "68000", "2": "6800", "12a": "TA"})) == [("document_box_missing", {"document_id": "w0", "box": "12a"})]


def test_a_couple_has_the_limit_and_the_question_on_page_1_twice():
    # 100,000 - 32,200 = 67,800. Tax Table row 67,800-67,850, joint: 7,643. Withheld 8,000: 357 back.
    papers = [common.w2("60000", "5000", b12a="TA 2500"), common.w2("40000", "3000", "spouse", b12a="TA 2500")]
    given = common.facts(*papers, status=common.JOINT, **{f"taxpayer.{WORK}": True, f"spouse.{WORK}": False}).model_copy(update={"year": 2026})
    done = compute_return(given)
    hand_cases.check_inputs(done)
    assert (amounts(done)["15"], amounts(done)["16"], done.outcome.amount) == (67800, 7643, 357)
    assert [name for name in done.boxes["f1040"] if name.startswith(WORK)] == [f"{WORK}.you.yes", f"{WORK}.spouse.no"]
    assert [code for code, _ in noted(done)] == ["main_home_not_answered", "drafts_used"]


@pytest.mark.parametrize("boxes,problem", [
    ({"12a": "TT 500.00"}, "w2_code_not_covered"), ({"12a": "TP 500.00"}, "w2_code_not_covered"), ({"14b": "102"}, "box_not_covered")])
def test_tips_and_overtime_are_for_a_wider_scope(boxes, problem, only_resident_w2):  # noqa: F811
    assert codes(facts({"1": "68000", "2": "6800", **boxes})) == {problem}


def test_a_gift_counts_without_itemizing_and_is_for_a_wider_scope(only_resident_w2):  # noqa: F811
    given = {"itemizable_items": "gifts", "itemized_amounts": {"charity": Decimal("300")}}
    assert codes(facts(("68000", "6800"), **given)) == {"itemized_deductions_not_covered"}
    assert compute_return(facts_of_2025(("68000", "6800"), **given)).outcome.amount == 385  # as without it


def test_the_limits_of_the_year():
    # Deferrals: 24,500, and 8,000 more from 50 on.
    assert computed({"1": "68000", "2": "6800", "12a": "D 24500"}).outcome.amount == 664
    assert codes(facts({"1": "68000", "2": "6800", "12a": "D 24500.01"})) == {"excess_deferral_possible"}
    assert computed({"1": "68000", "2": "6800", "12a": "D 32500"}, birth_date=date(1976, 6, 1)).outcome.amount == 664
    # Social Security tax from two employers: 2 x 5,890 - 11,439.00 = 341.
    one = {"1": "95000", "2": "15000", "3": "95000", "4": "5890", "5": "95000", "6": "1377.50"}
    assert amounts(computed(one, one), "sched_3") == {"11": 341, "15": 341}


def test_the_credit_is_asked_about_only_when_it_is_in_reach():
    # Born after December 31, 1961, and before January 2, 2002; earned income under 19,540.
    for wages, born, open_ in (("19539", date(1995, 3, 1), True), ("19540", date(1995, 3, 1), False),
                               ("9000", date(1962, 1, 1), True), ("9000", date(2002, 1, 1), True), ("9000", date(2002, 1, 2), False)):
        given = facts((wages, "0"), birth_date=born)
        if open_:
            assert set(EIC) <= asked(given)
            continue
        if wages == "9000":
            assert asked(given) == {"ssn_valid_for_work"}
            given = facts((wages, "0"), birth_date=born, ssn_valid_for_work=True)
        assert "27a" not in amounts(compute_return(given))


def test_a_paper_that_has_nothing_on_the_return():
    given = facts(("68000", "6800"), documents=[FactDocument(id="c", kind="1095-C", payer="Employer 0")])
    assert compute_return(given).outcome.amount == 664
