"""A filer whom someone else can claim as a dependent, and foreign tax on Forms 1099 without Form 1116. Every expected
figure is worked by hand beside it from the 2025 forms and instructions. All data is invented."""
from datetime import date
from decimal import Decimal as D

import pytest
from test_compute_common import (
    AOTC,
    APART,
    BANK,
    EIC,
    HEAD,
    HOME,
    JOINT,
    NUMBERS,
    SEPARATE,
    _read_the_law_once,  # noqa: F401 - a fixture
    amounts,
    asked,
    child,
    codes,
    facts,
    form,
    notes,
    of,
    refused,
    some,
    w2,
)

from taxfill_core import calc
from taxfill_core.checkup import CheckupFacts, checkup
from taxfill_core.compute.shared import standard_deduction
from taxfill_core.compute_return import compute_return
from taxfill_core.extract import DOC_SPECS
from taxfill_core.read_return import filed_from_entries

CLAIMED = {"claimed_as_dependent": True}
FILES = {**CLAIMED, "claimant_has_to_file": True}
YOUNG = {**CLAIMED, "birth_date": date(2006, 8, 8)}


# ── the standard deduction ───────────────────────────────────────────────────
def test_the_worksheet_for_dependents():
    # i1040gi p. 35: not over 900 of earned income, 1,350; else 450 more than it, never over the amount for the status.
    for status, earned, expected in (
            ("single", 0, 1350), ("single", 900, 1350), ("single", 901, 1351), ("single", 15299, 15749), ("single", 15300, 15750),
            ("single", 40000, 15750), (JOINT, 20000, 20450), (JOINT, 40000, 31500), (HEAD, 23000, 23450), (HEAD, 24000, 23625)):
        assert standard_deduction(2025, status, 0, 0, claimed=True, earned=earned)[0] == expected
    # Line 4b: 2,000 a box if single, 1,600 if married, on top of the limited amount.
    assert standard_deduction(2025, "single", 1, 1, claimed=True, earned=0)[0] == 1350 + 4000
    assert standard_deduction(2025, JOINT, 2, 0, claimed=True, earned=5000)[0] == 5450 + 3200


def test_the_examples_of_publication_501():
    # Pub. 501 (2025), p. 24. 1: age 16, wages 150, interest 780: 1,350.
    said = {**CLAIMED, **BANK, "ssn_valid_for_work": True}
    done = compute_return(facts(w2("150"), form("1099-INT", b1="780"), birth_date=date(2009, 5, 5), **said))
    assert some(done, "f1040", "9", "12e", "15") == (930, 1350, 0) and "12a.you_dependent" in done.boxes["f1040"]
    # 2: 22, a separate return, wages 3,800 and interest 1,500: 4,250. 5,300 - 4,250 = 1,050; row 1,050-1,075, middle
    # 1,062.50 x 10% = 106.25 -> 106.
    done = compute_return(facts(w2("3800"), form("1099-INT", b1="1500"), birth_date=date(2003, 5, 5), status=APART,
                                **SEPARATE, **said))
    assert some(done, "f1040", "12e", "15", "16") == (4250, 1050, 106)
    # 3: 18 and blind, wages 2,900 and interest 1,300: 3,350 + 2,000 = 5,350.
    done = compute_return(facts(w2("2900"), form("1099-INT", b1="1300"), birth_date=date(2007, 5, 5), **said | {"blind": True}))
    assert some(done, "f1040", "12e", "15") == (5350, 0) and "12d.you_blind" in done.boxes["f1040"]


def test_one_spouse_who_can_be_claimed_limits_a_joint_return():
    # 6,000 + 4,000 of wages: 10,450 instead of 31,500.
    given = facts(w2("6000", "100"), w2("4000", "0", "spouse"), status=JOINT, birth_date=date(2004, 1, 5),
                  **{"spouse.birth_date": date(2004, 6, 5), "spouse.claimed_as_dependent": True}, **NUMBERS)
    done = compute_return(given)
    assert some(done, "f1040", "12e", "15", "34") == (10450, 0, 100)
    assert [b for b in done.boxes["f1040"] if b.startswith("12a")] == ["12a.spouse_dependent"]


def test_a_spouse_who_itemizes_leaves_a_dependent_no_standard_deduction():
    done = compute_return(facts(w2("5000"), status=APART, **CLAIMED, **NUMBERS, **{**SEPARATE, "spouse_itemizes": True}))
    assert some(done, "f1040", "12e", "15") == (0, 5000)


def test_schedule_a_against_the_limited_deduction():
    # Wages 3,000, interest 2,000, property tax 4,000. 3,450 is less than 4,000, so Schedule A is the larger one.
    done = compute_return(facts(w2("3000"), form("1099-INT", b1="2000"), **YOUNG, **BANK, foreign_trust=False, **NUMBERS,
                                itemizable_items="property tax", itemized_amounts={"real_estate_tax": D(4000)}))
    assert some(done, "f1040", "11b", "12e", "15") == (5000, 4000, 1000)


def test_a_wrong_deduction_on_the_filed_return_is_not_put_down_to_age():
    # Wages 12,000: 12,450 leaves nothing to tax. Filed with 15,750, the amount of someone nobody can claim.
    given = facts(w2("12000", "500"), **YOUNG, **NUMBERS)
    done = compute_return(given)
    lines = {**dict.fromkeys(("1a", "1z", "9", "11a", "11b"), 12000), "12e": 15750, "14": 15750, "15": 0, "16": 0, "18": 0,
             "22": 0, "24": 0, "25a": 500, "25d": 500, "33": 500, "34": 500, "35a": 500}
    assert amounts(done)["12e"] == 12450
    filed = filed_from_entries("1040", lines, filing_status="single")
    found = checkup(filed, CheckupFacts(year=2025, facts=given, residency=given.residency), today=date(2026, 12, 22))
    reasons = {r.code for d in found.line_diffs if d.line == "12e" for r in d.reasons}
    assert reasons == {"standard_deduction_differs"}


# ── what else changes ────────────────────────────────────────────────────────
def test_no_earned_income_credit_without_a_child():
    # Wages 9,000 at 40: 649 on the flat part of the table (8,490 to 10,620). Step 4, question 6 (p. 42) ends it.
    paid = w2("9000", "100")
    assert asked(facts(paid, **CLAIMED, **NUMBERS, **EIC)) == {("taxpayer", "claimant_has_to_file")}
    done = compute_return(facts(paid, **FILES, **NUMBERS, **EIC))
    assert done.scope_id == "resident_w2" and some(done, "f1040", "12e", "27a", "34") == (9450, None, 100)
    assert "27c" not in done.boxes["f1040"]
    assert {r.question for r in done.not_due["f1040"]["27a"].inputs} >= {"taxpayer.claimant_has_to_file"}
    # "If the person who could claim you ... is not required to file, and isn't filing ... check 'No.'" Line 12a has no
    # such exception.
    done = compute_return(facts(paid, **CLAIMED, claimant_has_to_file=False, **NUMBERS, **EIC))
    assert some(done, "f1040", "12e", "27a", "34") == (9450, 649, 749)
    # Someone who could be a qualifying child stops at question 5, and is not asked question 6.
    done = compute_return(facts(paid, **CLAIMED, **NUMBERS, **{**EIC, "eic_child_of_another": True, "eic_other_has_to_file": True}))
    assert "27a" not in amounts(done) and "27c" in done.boxes["f1040"]
    # The same in the wider scope: 9,000 and 100 of interest, still on the flat part. 9,100 - 9,450 leaves no tax.
    bank = form("1099-INT", b1="100")
    for has_to_file, credit in ((True, None), (False, 649)):
        done = compute_return(facts(paid, bank, **CLAIMED, claimant_has_to_file=has_to_file, **BANK, **NUMBERS, **EIC))
        assert done.scope_id == "resident_common" and amounts(done).get("27a") == credit


def test_a_joint_return_skips_that_question():
    # Step 4, question 4: "Yes. Skip questions 5 and 6". 9,000 of wages: 649.
    done = compute_return(facts(w2("9000"), status=JOINT, **CLAIMED, **NUMBERS, eic_disallowed_before=False,
                                main_home_in_us=True, **{"spouse.main_home_in_us": True}))
    assert some(done, "f1040", "12e", "27a") == (9450, 649)


def test_student_loan_interest_of_someone_who_is_claimed():
    # i1040gi p. 99: "You ... aren't claimed as a dependent". 40,000 - 15,750 = 24,250, middle 24,275: 1,192.50 + 12% x
    # 12,350 = 2,674.50 -> 2,675. With the 1,000: 23,250, middle 23,275: 2,554.50 -> 2,555.
    given = lambda **said: facts(w2("40000", "2000"), form("1098-E", b1="1000"), **CLAIMED, **said)  # noqa: E731
    assert asked(given()) == {("taxpayer", "claimed_on_another_return")}
    done = compute_return(given(claimed_on_another_return=True))
    assert some(done, "f1040", "10", "16") == (None, 2675) and notes(done) == ["student_loan_interest_not_for_a_dependent"]
    done = compute_return(given(claimed_on_another_return=False))
    assert some(done, "f1040", "10", "16") == (1000, 2555) and "underpayment_penalty_not_figured" not in notes(done)


def test_education_credits_of_someone_who_is_claimed():
    # i8863 p. 2: claimed, the costs count as the parent's. Not claimed, "only the student can claim the credit". Tax on
    # 30,000 - 15,750 = 14,250, middle 14,275: 1,474.50 -> 1,475, which the 2,500 takes away.
    said = {**YOUNG, "other_items": ["education_costs"], "education_expenses": D(4000), **AOTC, **NUMBERS,
            "full_time_student": True, "earned_over_half_support": False, "parent_alive": True}
    done = compute_return(facts(w2("30000", "1000"), claimed_on_another_return=True, **said))
    assert some(done, "f1040", "16", "20", "22", "29") == (1475, None, 1475, None) and "f8863" not in done.forms
    assert notes(done) == ["education_credits_not_for_a_dependent"]
    done = compute_return(facts(w2("30000", "1000"), claimed_on_another_return=False, **said))
    assert some(done, "f1040", "16", "20", "22", "29") == (1475, 1475, 0, None)


def test_the_savers_credit_of_someone_who_is_claimed():
    # i1040gi p. 116: not for a person who "is claimed as a dependent on someone else's 2025 tax return".
    given = lambda **said: facts(w2("25000", "2000", b12a="D 500"), **CLAIMED, full_time_student=False, **said)  # noqa: E731
    assert asked(given()) == {("taxpayer", "claimed_on_another_return")}
    assert compute_return(given(claimed_on_another_return=True))
    assert codes(given(claimed_on_another_return=False)) == {"savers_credit_may_be_due"}


def test_a_dependent_has_no_dependents():
    given = lambda **said: facts(w2("60000", "5000"), status=HEAD, married_at_year_end=False, kids=[child()],  # noqa: E731
                                 **CLAIMED, **NUMBERS, **of("each", 1, **HOME), **said)
    assert codes(given(claimant_has_to_file=True)) == {"dependents_of_a_dependent_not_covered"}
    # 60,000 - 23,625 = 36,375, middle 36,375: 1,700 + 12% x 19,375 = 4,025; less 2,200.
    assert some(compute_return(given(claimant_has_to_file=False)), "f1040", "12e", "16", "19", "22") == (23625, 4025, 2200, 1825)


def test_a_dependent_with_investment_income():
    # Over 2,700 of it is taxed at the parent's rate: Form 8615, which is not worked.
    said = {**YOUNG, **BANK, "full_time_student": True, "earned_over_half_support": False, "parent_alive": True,
            "foreign_trust": False, **NUMBERS}
    assert codes(facts(w2("5000"), form("1099-INT", b1="2701"), **said)) == {"child_unearned_income_tax_not_covered"}
    # 5,000 + 2,700 - 5,450 = 2,250; row 2,250-2,275, middle 2,262.50 x 10% = 226.25 -> 226.
    done = compute_return(facts(w2("5000"), form("1099-INT", b1="2700"), **said))
    assert some(done, "f1040", "12e", "15", "16") == (5450, 2250, 226)


@pytest.mark.parametrize("wages", ["5000", "15299", "30000", "68000"])
def test_two_scopes_agree_on_a_dependent(wages):
    from taxfill_core.compute.scopes import resident_common, resident_w2

    given = facts(w2(wages, "300"), **FILES, **NUMBERS, **EIC)
    one, other = resident_w2.SCOPE.compute(given), resident_common.SCOPE.compute(given)
    filled = [{k: v for k, v in amounts(done).items() if v} for done in (one, other)]
    assert filled[0] == filled[1] and one.outcome == other.outcome
    assert set(one.boxes["f1040"]) == set(other.boxes["f1040"])


# ── foreign tax ──────────────────────────────────────────────────────────────
MET = {"foreign_income_all_on_us_forms": True, "foreign_shares_held_16_days": True, "foreign_tax_creditable": True}
CLAIM = {**BANK, "foreign_trust": False, "foreign_tax_credit": "claim", **MET}


def test_foreign_tax_is_never_elected_in_silence():
    fund = form("1099-DIV", b1a="1000", b7="120")
    assert asked(facts(w2("80000", "9000"), fund, **BANK)) == {("taxpayer", "foreign_tax_credit")}
    assert asked(facts(w2("80000", "9000"), fund, **BANK, foreign_tax_credit="claim")) == {("taxpayer", q) for q in MET}
    # 81,000 - 15,750 = 65,250, middle 65,275: 5,578.50 + 22% x 16,800 = 9,274.50 -> 9,275.
    done = compute_return(facts(w2("80000", "9000"), fund, **CLAIM))
    assert some(done, "f1040", "16", "20", "22") == (9275, 120, 9155) and some(done, "sched_3", "1", "8") == (120, 120)
    line = done.forms["sched_3"]["1"].source
    assert [(r.document_id, r.box) for r in line.inputs] == [("d1", "7")] and line.citations
    done = compute_return(facts(w2("80000", "9000"), fund, **BANK, foreign_tax_credit="do_not_claim"))
    assert some(done, "f1040", "20", "22") == (None, 9275) and notes(done) == ["foreign_tax_credit_not_claimed"]


@pytest.mark.parametrize("question", MET)
def test_each_condition_is_the_persons(question):
    given = facts(w2("80000", "9000"), form("1099-INT", b1="1000", b6="50"), **{**CLAIM, question: False})
    assert refused(given) == [("foreign_tax_credit_not_covered", {"questions": [question]})]
    del given.answers[f"taxpayer.{question}"]
    given.unknown = [f"taxpayer.{question}"]
    assert codes(given) == {"question_unknown"}


def test_the_limit_counts_cents_and_the_whole_return():
    # "wasn't more than $300 (not more than $600 if married filing jointly)", both forms and both spouses together.
    for status, more, limit in (("single", {}, 300), (HEAD, {"married_at_year_end": False}, 300), (APART, SEPARATE, 300),
                                (JOINT, {}, 600)):
        def given(cents, status=status, more=more, limit=limit):
            return facts(w2("90000", "9000"), form("1099-INT", b1="100", b6="100.40"),
                         form("1099-DIV", b1a="1000", b7=str(limit - 101 + D(cents))), status=status, **CLAIM, **more)
        assert amounts(compute_return(given("0.60")), "sched_3")["1"] == limit
        assert refused(given("0.61")) == [("foreign_tax_credit_not_covered", {"limit": limit})]
        over = given("0.61")  # not claiming it does not get past the limit
        over.answers["taxpayer.foreign_tax_credit"] = "do_not_claim"
        assert codes(over) == {"foreign_tax_credit_not_covered"}


def test_the_credit_stops_at_the_tax_and_the_rest_is_lost():
    # 15,500 + 1,000 - 15,750 = 750; row 750-775, middle 762.50 x 10% = 76.25 -> 76. 120 - 76 = 44, for no other year.
    said = {**CLAIM, **NUMBERS, "birth_date": date(2002, 6, 1)}  # too young for the earned income credit
    done = compute_return(facts(w2("15500", "200"), form("1099-DIV", b1a="1000", b7="120"), **said))
    assert some(done, "f1040", "16", "20", "22") == (76, 76, 0) and done.forms["sched_3"]["1"].source.op == "smaller_of"
    assert [n.params for n in done.notes if n.code == "foreign_tax_over_the_tax_is_lost"] == [{"amount": 44}]
    # No tax, no credit: 14,000 + 1,000.
    done = compute_return(facts(w2("14000", "200"), form("1099-DIV", b1a="1000", b7="120"), **said))
    assert amounts(done)["16"] == 0 and "sched_3" not in done.forms and "1" in done.not_due["sched_3"]


def test_the_credits_after_it_have_less_tax_left():
    # Head of household: 30,000 + 1,000 - 23,625 = 7,375, middle 7,375: 737.50 -> 738. Less 100: 638 for the child tax
    # credit; 2,200 - 638 = 1,562 is under 1,700 and under 15% x 27,500, so 1,562 comes back on line 28.
    said = {**CLAIM, **NUMBERS, "married_at_year_end": False, **of("each", 1, **HOME, lived_with_you_in_us=True), **EIC}
    done = compute_return(facts(w2("30000", "0"), form("1099-DIV", b1a="1000", b7="100"), status=HEAD, kids=[child()], **said))
    assert some(done, "f1040", "16", "19", "20", "21", "22", "28") == (738, 638, 100, 738, 0, 1562)
    assert amounts(done, "sched_8812")["13"] == 638
    assert ("sched_3", "1") in {(r.form, r.line) for r in done.forms["sched_8812"]["13"].source.inputs}


def test_foreign_tax_on_no_form():
    given = {"other_items": ["foreign_tax_paid"]}
    assert ("item_not_covered", {"item": "foreign_tax_paid"}) in refused(facts(w2("80000", "9000"), **given))
    done = compute_return(facts(w2("80000", "9000"), form("1099-DIV", b1a="1000", b7="120"), **CLAIM, **given))
    assert amounts(done)["20"] == 120


def test_both_foreign_tax_boxes_can_be_typed():
    for kind, name in (("1099-INT", "6"), ("1099-DIV", "7")):
        found = next(b for b in DOC_SPECS[kind].boxes if b.key == name)
        assert found.label.endswith("Foreign tax paid") and found.type == "money"


def test_the_election_of_the_calculator_op_is_the_same_rule():
    done = calc.foreign_tax_credit_election("300", True, True, 2025, "single", regular_tax=1000)
    assert (done.de_minimis_limit, done.credit_on_schedule_3, done.credit_lost_to_regular_tax_cap) == (300, 300, 0)
