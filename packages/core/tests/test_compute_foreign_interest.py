"""Interest from banks abroad piece by piece: every stop, what is asked and when, the dollars, and a deposit over several years.
Whole returns are in test_hand_cases_foreign_interest.py. All data is invented; the figures are worked beside each test."""
from datetime import date
from decimal import Decimal as D

import pytest

import test_compute_common as common
import test_compute_dual_status as dual
from taxfill_core import foreign_papers
from taxfill_core.compute import foreign_interest
from taxfill_core.compute.foreign_interest import yearly_parts
from taxfill_core.compute_return import FactDocument, compute_return
from taxfill_core.foreign_papers import CURRENCIES, DEPOSIT, INTEREST, fund_word, rates, read_country
from test_compute_common import _read_the_law_once, amounts, codes, refused, w2  # noqa: F401

SAID = {"foreign_accounts": True, "foreign_trust": False, "foreign_account_products": "bank_interest", "foreign_accounts_all_entered": True}
CHINA = {"country": "China", "currency": "CNY"}


def bank(interest="4562.56", highest="276000", owner="taxpayer", **more):
    return (INTEREST, owner, {**CHINA, "interest": interest, "highest_balance": highest, **more})


def deposit(amount="300000", first="2025-06-18", last="2028-06-18", interest="15600", **more):
    return (DEPOSIT, "taxpayer", {**CHINA, "deposit_amount": amount, "first_day": first, "last_day": last, "interest_at_end": interest, **more})


def facts(*entries, wages="68000", **said):
    return common.facts(w2(wages, "6800"), *entries, **{**SAID, **said})


def notes(done, code):
    return [n.params for n in done.notes if n.code == code]


# ── dollars ──────────────────────────────────────────────────────────────────
def test_the_sum_is_rounded_and_not_each_bank():
    # 1,000 / 7.129 = 140.27 twice, and 10,000 / 87.133 = 114.77: 395.31 -> 395. Rounded one by one: 140 + 140 + 115 = 395;
    # with 1,003.50 yuan (140.76) twice 281.52 + 114.77 = 396.29 -> 396, and one by one 141 + 141 + 115 = 397.
    rupees = (INTEREST, "taxpayer", {"country": "India", "currency": "INR", "interest": "10000", "highest_balance": "300000"})
    done = compute_return(facts(bank("1003.50"), bank("1003.50"), rupees))
    assert amounts(done)["2b"] == 396
    rows = amounts(done, "sched_b")
    assert [rows[f"interest_{i}.amount"] for i in (1, 2, 3)] == [141, 141, 115] and rows["2"] == rows["4"] == 396
    assert done.forms["sched_b"]["2"].source.op == "add_with_cents"


def test_a_line_names_its_boxes_and_its_sources():
    line = compute_return(facts(bank())).forms["f1040"]["2b"]
    assert line.amount == 640  # 4,562.56 / 7.129 = 640.00
    source = compute_return(facts(bank())).forms["sched_b"]["interest_1.amount"].source
    assert [(r.document_id, r.box) for r in source.inputs] == [("d1", "interest")]
    assert any("Yearly average" in c.source for c in source.citations)


def test_two_accounts_at_one_bank_are_one_row():
    given = facts(bank("1000"), bank("2000"))
    for d in given.documents[1:]:
        d.payer = "First Example Bank"
    rows = [n for n in amounts(compute_return(given), "sched_b") if n.startswith("interest_")]
    assert rows == ["interest_1.amount"]


def test_a_few_cents_still_bring_schedule_b():
    # 3 / 7.129 = 0.42 -> 0. "had a financial interest in ... a financial account in a foreign country": the schedule is due.
    done = compute_return(facts(bank("3", "2000")))
    assert amounts(done).get("2b", 0) == 0 and "7a.yes" in done.boxes["sched_b"]


@pytest.mark.parametrize("year", [2025, 2026])
def test_there_is_a_rate_for_every_currency_that_is_offered(year):
    for currency in CURRENCIES:
        found = rates(currency, year)
        assert found is not None and found.average > 0 and found.last > 0 and found.provisional == (year == 2026 and currency != "USD")
    assert rates("ARS", year) is None


def test_the_mean_of_three_quarters_stands_in_for_2026():
    # (6.902 + 6.785 + 6.705) / 3 = 6.797; the balance goes by September 30.
    assert (rates("CNY", 2026).average, rates("CNY", 2026).last) == (D("6.797"), D("6.705"))


# ── the stops ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(("entries", "said", "code"), [
    ([bank()], {"foreign_account_products": "something_else"}, "foreign_account_income_not_covered"),
    ([bank()], {"foreign_account_products": "not_sure"}, "foreign_account_income_not_covered"),
    ([bank()], {"foreign_account_products": "recurring_deposit"}, "recurring_deposit_not_covered"),
    ([bank("10")], {"foreign_interest_left_out": True}, "foreign_interest_not_entered"),
    ([], {"foreign_account_income": True}, "foreign_interest_not_entered"),
    ([bank("40000", "300000")], {"d1.foreign_interest_checked": False}, "facts_contradict"),
    ([bank("-5")], {}, "negative_amount"),
    ([bank("100", tax_withheld="101")], {}, "facts_contradict"),
    ([bank("100", "2000", balance_december_31="2001")], {}, "facts_contradict"),
    ([deposit()], {"d1.deposit_ended_early": True}, "deposit_ended_early_not_covered"),
    ([deposit(first="2024-06-18", last="2027-06-18")], {"d1.deposit_ended_early": False, "d1.deposit_earlier_years": "not_declared"},
     "deposit_parts_not_declared"),
    ([deposit(first="2024-06-18", last="2027-06-18")], {"d1.deposit_ended_early": False, "d1.deposit_earlier_years": "not_resident_then"},
     "deposit_before_residency_not_covered"),
    ([deposit(first="2022-01-05", last="2024-01-05")], {}, "deposit_of_another_year"),
    ([deposit(first="2027-01-05", last="2025-01-05")], {}, "facts_contradict"),
])
def test_every_stop(entries, said, code):
    assert codes(facts(*entries, **said)) == {code}


@pytest.mark.parametrize("name", ["United States", "USA", "Puerto Rico", "Guam", "U.S. Virgin Islands"])
def test_a_bank_in_the_us_or_its_territories_is_not_abroad(name):
    assert read_country(name) is None  # 31 CFR 1010.100(hhh)
    assert read_country("Virgin Islands (British)") and read_country("Hong Kong")


def test_the_name_of_a_fund_stops():
    given = facts(bank())
    given.documents[1].payer = "Example 理财 Bank"
    assert refused(given) == [("foreign_entry_names_a_fund", {"document_id": "d1", "word": "理财"})]


@pytest.mark.parametrize(("name", "word"), [
    ("余额宝", "余额宝"), ("Yu'e Bao", "Yu'e Bao"), ("Example Mutual Fund", "Mutual Fund"), ("NPS account", "NPS"),
    ("First Example Bank", None), ("Sipsmith Bank", None), ("招商银行", None), ("Navy Savings Bank", None)])
def test_words_that_no_deposit_has(name, word):
    assert fund_word(name) == word


def test_a_box_that_is_empty_is_named():
    given = facts((INTEREST, "taxpayer", {"country": "China", "currency": "CNY", "highest_balance": "100"}))
    assert [p for c, p in refused(given)] == [{"document_id": "d1", "box": "interest"}]


# ── what is asked ────────────────────────────────────────────────────────────
def test_what_is_in_the_accounts_is_asked_once_they_paid_something():
    without = {"foreign_accounts": True, "foreign_trust": False}
    assert common.asked(common.facts(w2("68000", "6800"), **without)) == {("taxpayer", "foreign_account_income")}
    assert common.asked(common.facts(w2("68000", "6800"), **without, foreign_account_income=True)) == {("taxpayer", "foreign_account_products")}
    assert common.asked(common.facts(w2("68000", "6800"), bank(), **without)) == {("taxpayer", "foreign_account_products")}
    compute_return(common.facts(w2("68000", "6800"), **without, foreign_account_income=False))


def test_a_long_deposit_has_questions_of_its_own():
    assert common.asked(facts(deposit())) == {("d1", "deposit_ended_early")}
    begun = deposit(first="2024-06-18", last="2027-06-18")
    assert common.asked(facts(begun, **{"d1.deposit_ended_early": False})) == {("d1", "deposit_earlier_years")}
    compute_return(facts(deposit(), **{"d1.deposit_ended_early": False}))


def test_figures_that_hardly_fit_bring_a_note_and_change_nothing():
    # 276,000 yuan / 6.998 = 39,440 dollars, and 100 yuan are 14 dollars: under 0.1%. 40,000 of 300,000 yuan are over 10%.
    low, high = compute_return(facts(bank("100"))), compute_return(facts(bank("40000", "300000")))
    assert "foreign_interest_looks_low" in common.notes(low) and "foreign_interest_looks_high" in common.notes(high)
    said = compute_return(facts(bank("100"), foreign_interest_left_out=False)), compute_return(
        facts(bank("40000", "300000"), **{"d1.foreign_interest_checked": True}))
    assert amounts(low) == amounts(said[0]) and amounts(high) == amounts(said[1])
    assert not {"foreign_interest_looks_low", "foreign_interest_looks_high"} & {*common.notes(said[0]), *common.notes(said[1])}


# ── a deposit over several years ─────────────────────────────────────────────
def test_the_yearly_parts_add_up_to_the_interest():
    # 300,000 -> 315,600 in three years: 1.7041279% a year, on 300,000, 305,112.38 and 310,311.89.
    whole = yearly_parts(D(300000), D(15600), date(2025, 1, 1), date(2028, 1, 1))
    assert whole == {2025: D("5112.38"), 2026: D("5199.51"), 2027: D("5288.11"), 2028: D(0)}
    for first, last in ((date(2024, 2, 29), date(2027, 3, 1)), (date(2025, 6, 18), date(2028, 6, 18)), (date(2025, 3, 1), date(2026, 9, 14))):
        parts = yearly_parts(D(300000), D(15600), first, last)
        assert sum(parts.values()) == D(15600) and set(parts) == set(range(first.year, last.year + 1)) and min(parts.values()) >= 0


def test_a_year_or_less_counts_whole_at_its_end():
    ends = deposit(first="2024-06-18", last="2025-06-18", interest="4500")
    done = compute_return(facts(ends, **{"d1.deposit_ended_early": False}))
    assert amounts(done)["2b"] == 631  # 4,500 / 7.129 = 631.22
    begins = compute_return(facts(deposit(last="2026-06-18", interest="4500"), **{"d1.deposit_ended_early": False}))
    assert amounts(begins).get("2b", 0) == 0


def test_very_little_interest_is_not_spread():
    # 0.25% x 2 full years x (300,000 + interest): 1,500 yuan are less than 1,507.50, 1,600 are not less than 1,508.
    small, more = (compute_return(facts(deposit(last="2027-06-18", interest=i), **{"d1.deposit_ended_early": False})) for i in ("1500", "1600"))
    assert not notes(small, "long_deposit_part") and amounts(small).get("2b", 0) == 0
    assert notes(more, "long_deposit_part") and amounts(more)["2b"] > 0


# ── the reports beside the return ────────────────────────────────────────────
@pytest.mark.parametrize(("highest", "last", "code"), [
    ("69980", "100", "fbar_not_due"),              # 10,000 dollars, and it has to be more
    ("69981", "100", "fbar_accounts"),
    ("349900", "349900", "form_8938_under_limits"),   # 50,000
    ("349901", "349901", "form_8938_due"),
    ("349901", None, "form_8938_year_end_missing"),
    ("524851", "100", "form_8938_due"),            # over 75,000 on some day
])
def test_the_limits_of_the_reports(highest, last, code):
    more = {} if last is None else {"balance_december_31": last}
    done = compute_return(facts(bank("500", highest, **more), foreign_interest_left_out=False))
    assert code in common.notes(done)


def test_while_accounts_can_be_missing_nothing_is_said_to_be_under_a_limit():
    done = compute_return(facts(bank("500", "2000"), foreign_accounts_all_entered=None))
    assert not {"fbar_not_due", "form_8938_under_limits"} & set(common.notes(done))
    assert {"foreign_accounts_may_be_missing", "form_8938_not_checked"} <= set(common.notes(done))


# ── what hangs on the income ─────────────────────────────────────────────────
def test_the_net_investment_income_tax_counts_it():
    # 71,290 yuan / 7.129 = 10,000. 3.8% of the smaller of 10,000 and 225,000 + 10,000 - 200,000: 380.
    done = compute_return(facts(bank("71290", "3000000", balance_december_31="100"), wages="225000"))
    assert (amounts(done, "f8960")["1"], amounts(done, "f8960")["17"]) == (10000, 380)


def test_no_foreign_tax_is_credited():
    done = compute_return(facts(bank("5000", tax_withheld="500")))
    said = notes(done, "foreign_bank_tax_not_credited")[0]
    assert (said["percent"], said["taken_off"], said["at_most"]) == (10, 70, 70)  # 500 / 7.129 = 70.14; 10% of 5,000 is 500
    assert "sched_3" not in done.forms


# ── a year with two residencies ──────────────────────────────────────────────
def in_two_parts(*credits, interest="3000"):
    entry = FactDocument(id="b", kind=INTEREST, payer="First Example Bank", owner="taxpayer", boxes={
        **CHINA, "interest": interest, "highest_balance": "60000"})
    given = dual.facts(dual.PAID, entry, nonresident_period_state_tax=D(500), **SAID)
    if credits:
        given.answers["b.interest_credits"] = [{"day": day, "amount": amount} for day, amount in credits]
    return given


def test_the_day_of_the_credit_decides():
    start = in_two_parts().residency.starting_date
    before, on = start.fromordinal(start.toordinal() - 1).isoformat(), start.isoformat()
    done = compute_return(in_two_parts((before, "1000"), (on, "2000")))
    assert amounts(done)["2b"] == 281  # 2,000 / 7.129 = 280.54
    assert "2b" not in amounts(done, "f1040nr")
    assert amounts(compute_return(in_two_parts((before, "3000")))).get("2b", 0) == 0


def test_without_the_days_there_is_no_figure():
    assert common.asked(in_two_parts()) == {("b", "interest_credits")}
    start = in_two_parts().residency.starting_date.isoformat()
    assert codes(in_two_parts((start, "2999"))) == {"interest_credits_differ"}
    assert codes(in_two_parts(("2024-12-31", "3000"))) == {"interest_credits_differ"}


# ── who is no resident ───────────────────────────────────────────────────────
def test_every_code_of_this_part_is_on_the_lists():
    from taxfill_core.compute_return import all_questions

    assert foreign_interest.ANSWERS - {"foreign_accounts"} <= set(all_questions())
    assert set(foreign_interest.DOCUMENTS) == foreign_papers.KINDS
