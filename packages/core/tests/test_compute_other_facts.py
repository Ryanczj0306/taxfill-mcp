"""Answers that decide a figure although they are easily given wrong: each has the official test in its words or beside it."""
from decimal import Decimal as D

import test_compute_nonresident as abroad
from test_compute_common import NUMBERS, amounts, asked, codes, facts, form, w2

from taxfill_core.compute_return import compute_return


OPT = abroad.person("India").model_copy(update={"practical_training": True})


def on_opt(*documents, state=None, **answers):
    """From Brazil, on OPT all year, without a treaty: 90,000 of pay and 14,000 withheld."""
    return abroad.facts("Brazil", abroad.w2(b1="90000", b2="14000", **{f"b{k}": v for k, v in (state or {}).items()}), *documents,
                        **answers)


# ── a home that was sold ─────────────────────────────────────────────────────
def test_a_home_that_was_sold_stops_with_its_own_reason():
    for given in (facts(w2("110000", "15000"), other_items=["property_sale"]), on_opt(other_items=["property_sale"])):
        assert codes(given) == {"property_sale_not_covered"}


# ── state income tax ─────────────────────────────────────────────────────────
def test_state_tax_of_two_states_and_of_last_year():
    # Two states, 3,000 and 2,000 added up in box 17: 90,000 - 5,000 = 85,000; 5,578.50 + 22% x (85,025 - 48,475) = 13,619.50.
    california = {"15_state": "CA", "16": "90000", "17": "5000"}
    done = compute_return(on_opt(state=california))
    assert (amounts(done, "sched_a_nr")["1a"], done.outcome.kind, done.outcome.amount) == (5000, "refund", 380)
    # And 600 paid in April with last year's state return: 84,400; 5,578.50 + 22% x (84,425 - 48,475) = 13,487.50.
    paid = {"itemizable_items": "state tax", "itemized_amounts": {"state_local_tax": D(600)}}
    done = compute_return(on_opt(state=california, **paid))
    assert (amounts(done, "sched_a_nr")["1a"], amounts(done, "f1040nr")["16"], done.outcome.amount) == (5600, 13488, 512)
    done = compute_return(on_opt(**paid))  # none on the Form W-2: 89,400 is taxed 5,578.50 + 22% x (89,425 - 48,475) = 14,587.50
    assert (amounts(done, "sched_a_nr")["1a"], done.outcome.kind, done.outcome.amount) == (600, "owed", 588)
    # A treaty exempts 5,000 of this pay, and whose tax it was cannot be told.
    pay = abroad.w2(b1="24000", b2="1900")
    assert codes(abroad.facts("China", pay, treaty_exemption="claim", **paid)) == {"item_not_covered"}


def test_state_tax_paid_with_last_years_return_beside_a_mortgage():
    # 11,500 + 12,000 + 18,000 = 41,500 off 200,000: 158,500. 17,651 + 24% x (158,500 - 103,350) = 30,887. Without the 1,500
    # it was 31,247.
    given = facts(w2("200000", "36000", b15_state="NJ", b16="200000", b17="10000"), itemizable_items="a home",
                  mortgage_fully_deductible=True, itemized_amounts={
                      "state_local_tax": D(1500), "real_estate_tax": D(12000), "mortgage_interest": D(18000)}, **NUMBERS)
    done = compute_return(given)
    assert (amounts(done, "sched_a")["5a"], amounts(done)["16"], done.outcome.amount) == (11500, 30887, 5113)


# ── whose student loan ───────────────────────────────────────────────────────
def test_the_loan_of_somebody_else():
    # A mother pays her daughter's loan. 70,000 - 15,750 = 54,250: 5,578.50 + 22% x (54,275 - 48,475) = 6,854.50, not 6,304.50.
    given = facts(w2("70000", "7000"), form("1098-E", b1="2500"), **NUMBERS)
    assert compute_return(given).outcome.amount == 695
    given.answers["d1.loan_in_own_name"] = False
    done = compute_return(given)
    assert (amounts(done)["16"], done.outcome.amount) == (6855, 145)
    assert "student_loan_of_another" in {n.code for n in done.notes} and "sched_1" not in done.forms
    del given.answers["d1.loan_in_own_name"]
    assert asked(given) == {("d1", "loan_in_own_name")}


def test_the_loan_of_somebody_else_of_a_nonresident():
    # 90,000 is taxed 5,578.50 + 22% x (90,025 - 48,475) = 14,719.50. Of 2,500 a third is gone at 90,000 (from 85,000 to
    # 100,000), so 1,667: 88,333 is taxed 5,578.50 + 22% x (88,325 - 48,475) = 14,345.50.
    loan = abroad.FactDocument(id="l", kind="1098-E", boxes={"1": "2500"})
    given = on_opt(loan, claimed_as_dependent=False)
    assert compute_return(given).outcome.amount == 346
    given.answers["l.loan_in_own_name"] = False
    done = compute_return(given)
    assert done.outcome.amount == 720 and "student_loan_of_another" in {n.code for n in done.notes}
    del given.answers["l.loan_in_own_name"]
    assert abroad.codes(given) == {"loan_in_own_name"}


# ── items that leave the return as it is, or stop with a reason ──────────────
WORKER = w2("110000", "15000")  # 110,000 - 15,750 = 94,250: 5,578.50 + 22% x (94,275 - 48,475) = 15,654.50


def noted(done):
    return {n.code for n in done.notes}


def test_a_state_tax_refund_counts_only_after_itemizing():
    refund = form("1099-G", b2="800")
    for given in (facts(WORKER, other_items=["state_tax_refund"]), facts(WORKER, refund), on_opt(other_items=["state_tax_refund"])):
        assert abroad.codes(given) == {"itemized_refund_year"}
        given.answers["taxpayer.itemized_refund_year"] = False
        done = compute_return(given)
        assert "state_refund_not_taxed" in noted(done) and done.outcome.amount == (655 if given.form == "1040" else 720)
        given.answers["taxpayer.itemized_refund_year"] = True
        assert codes(given) == {"item_not_covered"}
    assert codes(facts(WORKER, form("1099-G", b1="800", b2="800"), itemized_refund_year=False)) == {"box_not_covered"}


def test_a_roth_ira_and_a_gift_from_abroad():
    done = compute_return(facts(WORKER, other_items=["roth_ira_contribution", "gift_from_abroad"]))
    assert done.outcome.amount == 655 and {"roth_ira_changes_nothing", "form_3520_due"} <= noted(done)
    assert "form_3520_due" not in noted(compute_return(on_opt(other_items=["gift_from_abroad"])))
    # With little income the money in a Roth IRA can bring the saver's credit, which is not worked.
    assert codes(facts(w2("30000", "2000"), other_items=["roth_ira_contribution"], full_time_student=False)) == {
        "savers_credit_may_be_due"}


def test_a_registered_partner_shares_the_pay():
    assert codes(facts(WORKER, other_items=["registered_partner"])) == {"community_property_not_covered"}


def test_income_from_abroad_of_a_nonresident():
    given = on_opt(other_items=["foreign_income"])
    assert abroad.codes(given) == {"foreign_pay_for_us_work"}
    given.answers["taxpayer.foreign_pay_for_us_work"] = False
    done = compute_return(given)
    assert done.outcome.amount == 720 and "foreign_income_not_taxed_here" in noted(done)
    given.answers["taxpayer.foreign_pay_for_us_work"] = True
    assert codes(given) == {"item_not_covered"}


def test_a_car_loan_of_a_nonresident():
    done = compute_return(on_opt(other_items=["car_loan_interest"]))
    assert done.outcome.amount == 720 and "deductions_not_allowed_for_nonresident" in noted(done)


# ── overtime and tips of a nonresident ───────────────────────────────────────
def test_overtime_and_tips_of_a_nonresident():
    # Schedule A 3,000 and overtime 3,000: 84,000. 5,578.50 + 22% x (84,025 - 48,475) = 13,399.50.
    state = {"15_state": "CA", "16": "90000", "17": "3000"}
    given = on_opt(state=state, other_items=["overtime_pay"])
    assert abroad.codes(given) == {"qualified_overtime"}
    given.answers["taxpayer.qualified_overtime"] = D(3000)
    assert abroad.codes(given) == {"ssn_valid_for_work"}
    given.answers["taxpayer.ssn_valid_for_work"] = True
    done = compute_return(given)
    assert (amounts(done, "f1040nr")["13c"], amounts(done, "sched_1a")["38"], done.outcome.kind, done.outcome.amount) == (
        3000, 3000, "refund", 600)
    given.answers["taxpayer.ssn_valid_for_work"] = False
    assert compute_return(given).outcome.amount == 60
    # Tips of 2,000 in box 7: 90,000 - 2,000 = 88,000 without a state's tax. 5,578.50 + 22% x (88,025 - 48,475) = 14,279.50.
    done = compute_return(on_opt(state={"7": "2000"}, qualified_tips=D(2000), ssn_valid_for_work=True))
    assert (amounts(done, "sched_1a")["13"], done.outcome.amount) == (2000, 280)
    # A treaty exempts a part of the pay, and nobody can say which hours it was for.
    pay = abroad.w2(b1="24000", b2="1900")
    assert codes(abroad.facts("China", pay, treaty_exemption="claim", other_items=["overtime_pay"])) == {"item_not_covered"}


# ── papers that only inform ──────────────────────────────────────────────────
def test_papers_that_change_nothing():
    bought = form("3922", **{"b3": "10", "b4": "20", "b5": "17"})
    roth = form("5498", b5="7100", b10="7000")
    done = compute_return(facts(WORKER, bought, roth))
    assert done.outcome.amount == 655 and {"espp_purchase_not_taxed", "roth_ira_changes_nothing"} <= noted(done)
    assert codes(facts(WORKER, form("5498", b1="7000", b5="7100"))) == {"box_not_covered"}


def test_foreign_tax_on_the_dividends_of_a_nonresident():
    # 14,720 and 30% of 50. The 3 of foreign tax bring no credit.
    fund = abroad.FactDocument(id="f", kind="1099-DIV", payer="Example Fund", boxes={"1a": "50", "7": "3"})
    done = compute_return(on_opt(fund, dividends_from_us_companies=True, foreign_status_certified=False))
    assert done.outcome.amount == 735 and "foreign_tax_credit_not_for_nonresident" in noted(done)


def test_the_indian_deduction_during_opt_is_the_persons_own_position():
    # 90,000 - 15,750 = 74,250: 5,578.50 + 22% x (74,275 - 48,475) = 11,254.50.
    pay = abroad.w2(b1="90000", b2="14000")
    done = compute_return(abroad.facts("India", pay, residency=OPT, treaty_standard_deduction="claim", blind=False, claimed_as_dependent=False))
    assert done.outcome.amount == 2745 and "treaty_student_work_is_your_position" in noted(done)


# ── dividends of real estate funds ───────────────────────────────────────────
def test_box_5_of_an_index_fund():
    # Box 5 has 12: 20% is 2.40, so 2. 110,300 - 15,750 = 94,550, less 2 = 94,548, of it 250 at 15% = 37.50. The other 94,298
    # is taxed 5,578.50 + 22% x (94,275 - 48,475) = 15,654.50. 15,655 + 37.50 rounds to 15,693, as it stood on the whole.
    fund = form("1099-DIV", b1a="300", b1b="250", b5="12")
    done = compute_return(facts(WORKER, fund, dividend_adjustments=False))
    assert amounts(done, "f8995") == {"6": 12, "8": 12, "9": 2, "10": 2, "11": 94550, "12": 250, "13": 94300, "14": 18860, "15": 2}
    assert (amounts(done)["13a"], amounts(done)["15"], amounts(done)["16"]) == (2, 94548, 15693) and done.outcome.amount == 693
    # 2 in the box: 20% is 0.40, and there is no form.
    done = compute_return(facts(WORKER, form("1099-DIV", b1a="300", b5="2"), dividend_adjustments=False))
    assert "f8995" not in done.forms
    # Above 197,300 of taxable income another form is due.
    assert codes(facts(w2("230000", "45000"), fund, dividend_adjustments=False, **NUMBERS)) == {"box_not_covered"}
