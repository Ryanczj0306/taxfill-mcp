"""Answers that decide a figure although they are easily given wrong: each has the official test in its words or beside it."""
from decimal import Decimal as D

import test_compute_nonresident as abroad
from test_compute_common import NUMBERS, amounts, asked, codes, facts, form, w2

from taxfill_core.compute_return import compute_return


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
