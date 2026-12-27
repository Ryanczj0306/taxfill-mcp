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


ENDS = {"d1.deposit_ended_early": False, "d1.deposit_money_after": "left"}


def bank(interest="4562.56", highest="276000", owner="taxpayer", **more):
    """The balance of December 31 is half of the highest one where a test does not give it."""
    return (INTEREST, owner, {k: v for k, v in {**CHINA, "interest": interest, "highest_balance": highest,
                                                "balance_december_31": str(D(highest) / 2), **more}.items() if v is not None})


def deposit(amount="300000", first="2025-06-18", last="2028-06-18", interest="15600", **more):
    return (DEPOSIT, "taxpayer", {**CHINA, "deposit_amount": amount, "first_day": first, "last_day": last, "interest_at_end": interest, **more})


def facts(*entries, wages="68000", **said):
    return common.facts(w2(wages, "6800"), *entries, **{**SAID, **said})


def one_bank(given):
    """The same with all entries at one bank."""
    for d in given.documents[1:]:
        d.payer = "First Example Bank"
    return given


def notes(done, code):
    return [n.params for n in done.notes if n.code == code]


# ── dollars ──────────────────────────────────────────────────────────────────
def test_the_sum_is_rounded_and_not_each_bank():
    # 1,000 / 7.129 = 140.27 twice, and 10,000 / 87.133 = 114.77: 395.31 -> 395. Rounded one by one: 140 + 140 + 115 = 395;
    # with 1,003.50 yuan (140.76) twice 281.52 + 114.77 = 396.29 -> 396, and one by one 141 + 141 + 115 = 397.
    rupees = (INTEREST, "taxpayer", {"country": "India", "currency": "INR", "interest": "10000", "highest_balance": "300000"})
    done = compute_return(facts(bank("1003.50", "30000"), bank("1003.50", "30000"), rupees))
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
    given = one_bank(facts(bank("1000", "30000"), bank("2000", "30000")))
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


def test_a_currency_that_the_irs_does_not_list_goes_by_the_treasury():
    # (25,565 + 26,118 + 26,425 + 26,295) / 4 = 26,100.75; (4.435 + 4.21 + 4.206 + 4.056) / 4 = 4.22675
    assert (rates("VND", 2025).average, rates("VND", 2025).last, rates("VND", 2025).average_name) == (D("26100.75"), D("26295.0"), "treasury")
    assert rates("MYR", 2025).average == D("4.227") and rates("CNY", 2025).average_name == "irs"
    done = compute_return(facts((INTEREST, "taxpayer", {"country": "Vietnam", "currency": "VND", "interest": "9500000", "highest_balance": "180000000"}), bank()))
    cited = [c.source for c in done.forms["sched_b"]["2"].source.citations] + [
        c.source for c in done.forms["sched_b"]["interest_1.amount"].source.citations]
    assert any("mean of March 31, June 30, September 30 and December 31, 2025" in c for c in cited) and any("Yearly average" in c for c in cited)


def test_the_mean_of_three_quarters_stands_in_for_2026():
    # (6.902 + 6.785 + 6.705) / 3 = 6.797; the balance goes by September 30.
    assert (rates("CNY", 2026).average, rates("CNY", 2026).last) == (D("6.797"), D("6.705"))


def test_a_rate_that_the_treasury_changed_within_a_quarter():
    """The mean is of the ends of the quarters: (1,524.5 + 1,550.88 + 1,355.01) / 3 = 1,476.7967 won, and not the 1,367.46 in force from
    August 31; (5.254 + 5.174 + 5.205) / 3 = 5.211 real. For balances the newest one counts, in force from December 15."""
    assert (rates("KRW", 2026).average, rates("KRW", 2026).last) == (D("1476.797"), D("1355.01"))
    assert (rates("BRL", 2026).average, rates("BRL", 2026).last) == (D("5.211"), D("5.781"))


# ── the stops ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(("entries", "said", "code"), [
    ([bank()], {"foreign_account_products": "something_else"}, "foreign_account_income_not_covered"),
    ([bank()], {"foreign_account_products": "not_sure"}, "foreign_account_income_not_covered"),
    ([bank()], {"foreign_account_products": "recurring_deposit"}, "recurring_deposit_not_covered"),
    ([bank("10")], {"foreign_interest_left_out": True}, "foreign_interest_not_entered"),
    ([], {"foreign_account_income": True}, "foreign_interest_not_entered"),
    ([bank()], {"foreign_account_products": "long_deposit"}, "long_deposit_not_entered"),
    ([], {"foreign_account_income": True, "foreign_account_products": "long_deposit"}, "long_deposit_not_entered"),
    ([bank()], {"foreign_accounts_all_entered": False, "foreign_interest_left_out": True}, "foreign_interest_not_entered"),
    ([bank("4000", "349901", balance_december_31=None)], {}, "year_end_balance_needed"),
    ([deposit(interest="0")], {}, "deposit_interest_needed"),
    ([deposit(interest="600")], {"d1.foreign_interest_checked": False, "d1.deposit_ended_early": False}, "facts_contradict"),
    ([deposit(tax_withheld="15601")], {"d1.deposit_ended_early": False}, "facts_contradict"),
    ([deposit(first="2024-06-18", last="2025-06-18", interest="4500")], {**ENDS, "d1.deposit_money_after": "long_deposit"},
     "deposit_money_not_entered"),
    ([deposit(first="2024-06-18", last="2025-06-18", interest="4500"), bank("5", "20000")], {**ENDS, "d1.deposit_money_after": "account"},
     "deposit_money_not_entered"),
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
    ("招商份额", "份额"), ("Growth Fund", "Fund"), ("United Units Bank", "Units"), ("United Bank", None), ("First Example Bank", None), ("Sipsmith Bank", None), ("招商银行", None), ("Navy Savings Bank", None)])
def test_words_that_no_deposit_has(name, word):
    assert fund_word(name) == word


def test_a_box_that_is_empty_is_named():
    given = facts(bank(None, "100"))
    assert [p for c, p in refused(given)] == [{"document_id": "d1", "box": "interest"}]


# ── what is asked ────────────────────────────────────────────────────────────
def test_what_is_in_the_accounts_is_asked_once_they_paid_something():
    without = {"foreign_accounts": True, "foreign_trust": False}
    assert common.asked(common.facts(w2("68000", "6800"), **without)) == {("taxpayer", "foreign_account_income")}
    assert common.asked(common.facts(w2("68000", "6800"), **without, foreign_account_income=True)) == {("taxpayer", "foreign_account_products")}
    assert common.asked(common.facts(w2("68000", "6800"), bank(), **without)) == {
        ("taxpayer", "foreign_account_products"), ("taxpayer", "foreign_accounts_all_entered")}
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
    done = compute_return(facts(ends, **ENDS))
    assert amounts(done)["2b"] == 631  # 4,500 / 7.129 = 631.22
    begins = compute_return(facts(deposit(last="2026-06-18", interest="4500"), **{"d1.deposit_ended_early": False}))
    assert amounts(begins).get("2b", 0) == 0
    assert notes(begins, "deposit_taxed_at_the_end") == [{"document_id": "d1", "year": 2026, "short": True}]


def test_very_little_interest_is_not_spread():
    # 0.25% x 2 full years x (300,000 + interest): 1,500 yuan are less than 1,507.50, 1,600 are not less than 1,508.
    said = {"d1.deposit_ended_early": False, "d1.foreign_interest_checked": True}  # 0.27% a year is little
    small, more = (compute_return(facts(deposit(last="2027-06-18", interest=i), **said)) for i in ("1500", "1600"))
    assert notes(small, "deposit_taxed_at_the_end") == [{"document_id": "d1", "year": 2027, "short": False}]
    assert not notes(small, "long_deposit_part") and amounts(small).get("2b", 0) == 0
    assert notes(more, "long_deposit_part") and amounts(more)["2b"] > 0


# ── the reports beside the return ────────────────────────────────────────────
@pytest.mark.parametrize(("highest", "last", "code"), [
    ("69980", "100", "fbar_not_due"),              # 10,000 dollars, and it has to be more
    ("69981", "100", "fbar_accounts"),
    ("349900", "349900", "form_8938_under_limits"),   # 50,000
    ("349901", "349901", "form_8938_due"),
    ("524851", "100", "form_8938_due"),            # over 75,000 on some day
])
def test_the_limits_of_the_reports(highest, last, code):
    more = {} if last is None else {"balance_december_31": last}
    done = compute_return(facts(bank("500", highest, **more), foreign_interest_left_out=False))
    assert code in common.notes(done)


def test_while_accounts_can_be_missing_nothing_is_said_to_be_under_a_limit():
    given = facts(bank("500", "2000"), foreign_accounts_all_entered=None)
    assert common.asked(given) == {("taxpayer", "foreign_accounts_all_entered")}
    given.unknown.append("taxpayer.foreign_accounts_all_entered")
    assert common.asked(given) == {("taxpayer", "foreign_interest_left_out")}
    given.answers["taxpayer.foreign_interest_left_out"] = False
    done = compute_return(given)
    assert not {"fbar_not_due", "form_8938_under_limits"} & set(common.notes(done))
    assert {"foreign_accounts_may_be_missing", "form_8938_not_checked", "fbar_not_decided"} <= set(common.notes(done))


def test_accounts_that_are_not_entered_have_to_be_without_interest():
    # "No" to "are all accounts entered": the figure would leave out what the others paid (Pub. 525 (2025), p. 2).
    given = facts(bank("100", "30000"), foreign_accounts_all_entered=False)
    assert common.asked(given) == {("taxpayer", "foreign_interest_left_out")}
    given.answers["taxpayer.foreign_interest_left_out"] = False
    assert "foreign_accounts_not_entered" in common.notes(compute_return(given))


def test_not_knowing_of_an_account_leaves_its_income_to_be_asked():
    given = common.facts(w2("68000", "6800"), foreign_trust=False)
    given.answers.pop("taxpayer.foreign_accounts", None)
    given.unknown.append("taxpayer.foreign_accounts")
    assert common.asked(given) == {("taxpayer", "foreign_account_income")}
    given.answers["taxpayer.foreign_account_income"] = False
    assert "fbar_not_decided" in common.notes(compute_return(given))
    given.answers["taxpayer.foreign_account_income"] = True
    assert codes(given) == {"foreign_interest_not_entered"}


def test_interest_of_zero_is_asked_about_below_the_limit_too():
    # A deposit of 60,000 yuan whose app shows no interest yet: 60,000 / 6.998 = 8,574 dollars.
    assert "foreign_interest_looks_low" in common.notes(compute_return(facts(bank("0", "60000"))))
    said = compute_return(facts(bank("0", "60000"), foreign_interest_left_out=False))
    assert notes(said, "foreign_interest_stays_low") == [{"interest": 0, "highest": 8574, "deposits": False}]
    assert "foreign_interest_looks_low" not in common.notes(compute_return(facts(bank("0", "6000"))))
    # Good interest at one bank does not hide the 0 at another.
    assert "foreign_interest_looks_low" in common.notes(compute_return(facts(bank("3000", "150000"), bank("0", "60000"))))


def test_after_a_stop_nothing_is_asked_about_missing_interest():
    begun = deposit(first="2023-06-01", last="2026-06-01")
    given = facts(begun, bank("0", "80000"), **{"d1.deposit_ended_early": False, "d1.deposit_earlier_years": "not_resident_then"})
    assert codes(given) == {"deposit_before_residency_not_covered"}
    assert ("taxpayer", "foreign_interest_left_out") not in common.asked(given)


@pytest.mark.parametrize(("entry", "asked"), [
    (deposit("60000", last="2028-06-18", interest="4680"), False),    # 2.5% a year
    (deposit("60000", last="2028-06-18", interest="2.60"), True),     # the rate in place of the interest
    (deposit("200000", last="2038-06-18", interest="15600"), True),   # ten years too late
    (deposit("20000", last="2028-06-18", interest="15600"), True),    # a zero is missing
    (deposit("60000", last="2028-06-18", interest="1560"), True),     # the interest of one year of three: 0.86%
    (deposit("60000", last="2028-06-18", interest="2250"), False),    # 1.25% in each of three years: 1.24%
    (deposit("100000", last="2028-06-18", interest="7000", currency="INR"), True),   # 7% for one year of three: 2.28%
    (deposit("100000", last="2028-06-18", interest="22504", currency="INR"), False),  # 7% in each
])
def test_a_long_deposit_whose_figures_look_odd(entry, asked):
    given = facts(entry, **{"d1.deposit_ended_early": False})
    if asked:
        assert common.asked(given) == {("d1", "foreign_interest_checked")}
    else:
        compute_return(given)


def test_the_yield_that_the_question_names():
    kind, owner, boxes = deposit("200000", "2025-01-01", "2028-01-01", "15600")
    assert foreign_interest.yield_percent(FactDocument(id="d1", kind=kind, owner=owner, boxes=boxes)) == "2.54"


def test_where_the_money_of_a_deposit_went():
    ended = deposit("400000", "2022-03-01", "2025-03-01", "33000")
    said = {"d1.deposit_ended_early": False, "d1.deposit_earlier_years": "declared"}
    assert common.asked(facts(ended, **said)) == {("d1", "deposit_money_after")}
    # In an account that is entered, with its own balance on December 31: 433,000 yuan are 61,875 dollars, over 50,000.
    held = bank("900", "433900", balance_december_31="433900")
    done = compute_return(facts(ended, held, **said, **{"d1.deposit_money_after": "account"}))
    assert notes(done, "form_8938_due")[0]["year_end"] == 62004


def matured(amount="60000", interest="4680", last="2025-06-18", first="2022-06-18"):
    return deposit(amount, first, last, interest)


INTO_ACCOUNT = {"d1.deposit_ended_early": False, "d1.deposit_earlier_years": "declared", "d1.deposit_money_after": "account"}


def test_a_deposit_that_ended_into_the_account_of_the_same_bank():
    """64,680 yuan were in the deposit and then in the account: 9,243 and 9,246 dollars. "each account must be valued separately"
    and "aggregate of the maximum account values": 18,489, so an FBAR. Nobody is asked to take the money out again."""
    given = one_bank(facts(matured(), bank("28.52", "64700"), **INTO_ACCOUNT))
    done = compute_return(given)
    assert notes(done, "fbar_accounts")[0]["total"] == 18489
    assert "deposit_may_count_twice" not in common.notes(done)
    # Too small a balance is a stop, and the stop names the money. With it in the balance the return goes on.
    given.documents[2].boxes["highest_balance"], given.documents[2].boxes["balance_december_31"] = "3000", "3000"
    stop, = refused(given)
    assert stop == ("deposit_money_not_entered", {"document_id": "d1", "said": "account", "foreign": "64680.00", "currency": "CNY"})


@pytest.mark.parametrize(("ended", "interest", "asked"), [
    (matured(), "20", False),
    (matured(), "4700", True),   # the 4,680 of the deposit and 20 of the account
    (matured(last="2025-01-01", first="2022-01-01"), "4700", True),         # nothing of it is left for this year
    (matured(interest="1500", first="2024-06-18"), "1520", True),           # one year, typed as a long deposit
    (deposit("60000", "2022-06-18", "2025-06-18", "4680", tax_withheld="156"), "3000", True),  # tax of three years came off
    (deposit("60000", "2022-06-18", "2025-06-18", "4680", country="Hong Kong"), "4700", False),
    (matured(), "4679", True),   # typed a little off
    (matured(), "4400", False),  # 94% of it
])
def test_the_interest_of_a_deposit_is_in_the_list_of_the_account_too(ended, interest, asked):
    given = facts(ended, bank(interest, "64700"), **INTO_ACCOUNT)
    if not asked:
        compute_return(given)
        return
    assert common.asked(given) == {("d2", "deposit_interest_in_account")}
    given.answers["d2.deposit_interest_in_account"] = True
    assert refused(given) == [("deposit_interest_counted_twice", {"document_id": "d2"})]
    given.answers["d2.deposit_interest_in_account"] = False
    compute_return(given)


def test_on_a_joint_return_the_account_can_be_the_spouses():
    """The interest of both goes on one line 2b there."""
    given = facts(matured(), bank("4700", "64700", owner="spouse"), **INTO_ACCOUNT, status=common.JOINT)
    assert ("d2", "deposit_interest_in_account") in common.asked(given)


def test_a_deposit_that_began_on_december_31_has_one_day():
    """(315,600 / 300,000) ^ (1/3) - 1 = 1.70413%: 5,112.4 yuan in the first year, 14.01 on one of its 365 days, 1.96 dollars."""
    done = compute_return(facts(deposit("300000", "2025-12-31", "2028-12-31", "15600"), **{"d1.deposit_ended_early": False}))
    assert amounts(done)["2b"] == 2


def test_the_sum_was_renewed_and_the_interest_went_into_the_account():
    """The old one: 1.078 ^ (1/3) - 1 = 2.5352%, 1,599.2 yuan in the third year, 168 of 365 days: 736.1. The new one: 1.05 ^ (1/3) - 1 =
    1.6396%, 983.8 yuan in the first year, 197 days: 531.0. With 30 of the account 1,297.1 yuan / 7.129 = 181.9."""
    said = {**INTO_ACCOUNT, "d1.deposit_money_after": "long_deposit", "d2.deposit_ended_early": False}
    renewed = deposit("60000", "2025-06-18", "2028-06-18", "3000")
    assert amounts(compute_return(one_bank(facts(matured(), renewed, bank("30", "10000"), **said))))["2b"] == 182
    given = one_bank(facts(matured(), renewed, bank("4700", "10000"), **said))
    assert common.asked(given) == {("d3", "deposit_interest_in_account")}
    given.answers["d3.deposit_interest_in_account"] = True
    assert refused(given) == [("deposit_interest_counted_twice", {"document_id": "d3"})]


def test_the_note_about_little_interest_leaves_out_the_deposits():
    # 64,700 / 6.998 = 9,245.5: the account alone, while the FBAR has 18,489.
    done = compute_return(facts(matured(), bank("20", "64700"), **INTO_ACCOUNT, foreign_interest_left_out=False))
    assert notes(done, "foreign_interest_stays_low") == [{"interest": 3, "highest": 9246, "deposits": True}]


def test_the_money_can_go_into_a_shorter_deposit_with_an_entry_of_its_own():
    shorter = deposit("64680", "2025-06-18", "2026-06-18", "900")
    compute_return(facts(matured(), shorter, **INTO_ACCOUNT, **{"d2.deposit_ended_early": False}))
    # Half of it renewed, the other half paid out: both together are the money.
    half = deposit("32000", "2025-06-18", "2028-06-18", "1500")
    given = facts(matured(), half, bank("5", "33000"), **INTO_ACCOUNT, **{"d2.deposit_ended_early": False})
    compute_return(given)
    assert codes(facts(matured(), bank("5", "33000"), **INTO_ACCOUNT)) == {"deposit_money_not_entered"}


@pytest.mark.parametrize("new", [None, "2025-12-31"])
def test_a_deposit_that_ended_on_december_31_was_there_on_that_day(new):
    """433,000 yuan are 61,875 dollars. The new deposit has the same money, whether it began on that day or on January 1."""
    said = {"d1.deposit_ended_early": False, "d1.deposit_earlier_years": "declared", "d2.deposit_ended_early": False}
    more = [] if new is None else [deposit("433000", new, "2028-12-31", "25980")]
    done = compute_return(facts(matured("400000", "33000", "2025-12-31", "2022-12-31"), *more, **said))
    found, = notes(done, "form_8938_due")
    assert (found["highest"], found["year_end"], found["at_least"]) == (61875, 61875, False)


def test_a_deposit_that_ended_on_december_31_into_the_account():
    """216,000 yuan, 30,866 dollars, are in the account on the evening of December 31. Both entries have them for that day: 61,732 and
    over 50,000. Once they are one sum: 30,866. The FBAR takes the highest value of each."""
    said = {"d1.deposit_ended_early": False, "d1.deposit_earlier_years": "declared"}
    ended = matured("200000", "16000", "2025-12-31", "2022-12-31")
    given = one_bank(facts(ended, bank("500", "216000", balance_december_31="216000"), **said))
    assert common.asked(given) == {("d2", "deposit_in_balance")}
    given.answers["d2.deposit_in_balance"] = True
    assert refused(given) == [("deposit_counted_twice", {"document_id": "d2", "which": "ended"})]
    given.answers["d2.deposit_in_balance"] = False
    assert notes(compute_return(given), "form_8938_due")[0]["year_end"] == 61732
    # Taken out of that day, and left in the highest balance: the return goes on without another word about it.
    del given.answers["d2.deposit_in_balance"]
    given.documents[2].boxes["balance_december_31"] = "0"
    done = compute_return(given)
    assert not notes(done, "form_8938_due") and notes(done, "fbar_accounts")[0]["total"] == 61732
    # Far below or above the limit either way, nobody is asked.
    small = one_bank(facts(matured("60000", "4680", "2025-12-31", "2022-12-31"), bank("50", "64700", balance_december_31="64700"), **said))
    compute_return(small)


def test_a_deposit_that_ended_on_december_31_into_another_bank():
    """The same sums as above, and the money went to another bank on that day."""
    said = {"d1.deposit_ended_early": False, "d1.deposit_earlier_years": "declared"}
    given = facts(matured("200000", "16000", "2025-12-31", "2022-12-31"), bank("500", "216000", balance_december_31="216000"), **said)
    assert common.asked(given) == {("d2", "deposit_in_balance")}
    given.answers["d2.deposit_in_balance"] = True
    assert refused(given) == [("deposit_counted_twice", {"document_id": "d2", "which": "ended"})]
    given.documents[2].boxes["balance_december_31"] = "0"
    del given.answers["d2.deposit_in_balance"]
    assert not notes(compute_return(given), "form_8938_due")


def test_a_running_deposit_beside_one_that_ended_on_december_31():
    """In the balance of 280,000 yuan are the 216,000 of the one and the 60,000 of the other. Three entries: 556,000 yuan, 79,451 dollars.
    Without the two sums in the account: 280,000 yuan, 40,012 dollars."""
    said = {"d1.deposit_ended_early": False, "d1.deposit_earlier_years": "declared", "d2.deposit_ended_early": False}
    given = one_bank(facts(matured("200000", "16000", "2025-12-31", "2022-12-31"), deposit("60000", interest="4000"),
                           bank("500", "280000", balance_december_31="280000"), **said))
    assert common.asked(given) == {("d3", "deposit_in_balance")}
    given.answers["d3.deposit_in_balance"] = True
    assert refused(given) == [("deposit_counted_twice", {"document_id": "d3", "which": "both"})]
    del given.answers["d3.deposit_in_balance"]
    given.documents[3].boxes |= {"highest_balance": "220000", "balance_december_31": "4000"}
    assert not notes(compute_return(given), "form_8938_due")


def test_a_deposit_that_ended_on_january_1_has_nothing_left():
    # "the daily portions ... for each day during the taxable year" (IRC 1272(a)(1)): the last of them is December 31, 2024.
    given = facts(matured("60000", "4680", "2025-01-01", "2022-01-01"), **{**INTO_ACCOUNT, "d1.deposit_money_after": "left"})
    done = compute_return(given)
    part, = notes(done, "long_deposit_part")
    assert (part["foreign"], part["foreign_left"], part["dollars"], part["percent"]) == ("0.00", "0.00", 0, "2.54")
    assert amounts(done).get("2b", 0) == 0 and not notes(done, "foreign_interest_in_two_parts")


def test_one_sum_of_money_counts_once_on_a_day():
    # 300,000 yuan until March 1 and the same money, 312,000, from then on: 44,585 dollars on every day and not 89,170.
    ended, new = deposit("300000", "2023-03-01", "2025-03-01", "12000"), deposit("312000", "2025-03-01", "2027-03-01", "12500")
    said = {"d1.deposit_ended_early": False, "d1.deposit_earlier_years": "declared", "d1.deposit_money_after": "long_deposit",
            "d2.deposit_ended_early": False}
    done = compute_return(facts(ended, new, **said))
    assert notes(done, "form_8938_under_limits")[0]["highest"] == 44585
    # Between two accounts nobody knows the days: 280,000 yuan are 40,012 dollars in each.
    two = [bank("3000", "280000", balance_december_31="1000")] * 2
    assert common.asked(facts(*two)) == {("taxpayer", "foreign_accounts_over_day_limit")}
    codes_ = [set(common.notes(compute_return(facts(*two, foreign_accounts_over_day_limit=said)))) for said in (True, False)]
    assert "form_8938_due" in codes_[0] and "form_8938_under_limits" in codes_[1]


def test_what_is_known_of_december_31_is_the_reason():
    """433,000 yuan in a deposit are 61,875 dollars on December 31. Of the account nobody has said it, and all together never came to
    75,000."""
    given = facts(deposit("433000", interest="25980"), bank("50", "70000", balance_december_31=None), **{"d1.deposit_ended_early": False})
    found, = notes(compute_return(given), "form_8938_due")
    assert (found["highest"], found["year_end"], found["at_least"]) == (71878, 61875, True)


def test_a_deposit_that_may_be_in_the_balance_of_the_account_too():
    # 62,000 yuan with the 60,000 of the deposit in them are 8,860 dollars; both entries together would be 17,434.
    given = one_bank(facts(deposit("60000", interest="4000"), bank("50", "62000"), **{"d1.deposit_ended_early": False}))
    assert common.asked(given) == {("d2", "deposit_in_balance")}
    given.answers["d2.deposit_in_balance"] = False
    assert notes(compute_return(given), "fbar_accounts")[0]["total"] == 17434
    given.answers["d2.deposit_in_balance"] = True
    assert codes(given) == {"deposit_counted_twice"}
    # Over the limit either way: the figures do not wait, and the amounts to copy can be wrong.
    given = one_bank(facts(deposit("60000", interest="4000"), bank("2000", "162000"), **{"d1.deposit_ended_early": False}))
    assert notes(compute_return(given), "deposit_may_count_twice") == [{"questions": ["d2.deposit_in_balance"]}]
    given.answers["d2.deposit_in_balance"] = False
    assert not notes(compute_return(given), "deposit_may_count_twice")
    given.answers["d2.deposit_in_balance"] = True
    assert codes(given) == {"deposit_counted_twice"}
    # At another bank there is nothing to ask.
    done = compute_return(facts(deposit("60000", interest="4000"), bank("50", "62000"), **{"d1.deposit_ended_early": False}))
    assert not notes(done, "deposit_may_count_twice")


def test_a_deposit_that_ended_is_looked_for_by_what_was_paid_in():
    """While it ran, the bank showed 60,050 for both. That is less than the 64,680 of its last day."""
    said = {"d1.deposit_ended_early": False, "d1.deposit_earlier_years": "declared", "d1.deposit_money_after": "left"}
    assert common.asked(one_bank(facts(matured(), bank("5", "60050"), **said))) == {("d2", "deposit_in_balance")}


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


def test_tax_that_a_bank_took_off_a_long_deposit_is_named():
    done = compute_return(facts(deposit(tax_withheld="800"), **{"d1.deposit_ended_early": False}))
    assert notes(done, "foreign_bank_tax_not_credited")[0]["taken_off"] == 112  # 800 / 7.129


def test_a_sum_that_differs_from_the_printed_rows_is_explained():
    # 1.40 and 1.40 dollars are printed as 1 and 1, and together they are 3.
    dollars = {"currency": "USD", "highest_balance": "500", "balance_december_31": "500"}
    done = compute_return(facts(bank("1.40", **dollars), bank("1.40", **dollars)))
    assert notes(done, "schedule_b_added_with_cents") == [{"listed": 2, "total": 3}]
    assert not notes(compute_return(facts(bank())), "schedule_b_added_with_cents")


def test_the_estimate_leaves_the_reports_open_until_december_31():
    # 66,500 yuan are 9,918 dollars by the rate of September 30, 2026; the one of December 31 decides.
    year = {"year": 2026}
    given = facts(bank("2610", "66500")).model_copy(update=year)
    assert notes(compute_return(given), "fbar_not_due") == [{"total": 9918, "provisional": True}]
    big = facts(bank("4000", "349901", balance_december_31=None)).model_copy(update=year)
    assert "form_8938_year_end_missing" in common.notes(compute_return(big))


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


@pytest.mark.parametrize("first", ["2022-01-02", "2024-01-02"])
def test_a_deposit_that_ended_before_the_first_day_as_a_resident(first):
    """All of its interest was earned and paid as a nonresident, whatever its term: nothing is taxed (IRC 872(a)), and nothing stops."""
    given = in_two_parts((in_two_parts().residency.starting_date.isoformat(), "3000"))
    assert given.residency.starting_date > date(2025, 1, 2)
    given.documents.append(FactDocument(id="c", kind=DEPOSIT, payer="First Example Bank", owner="taxpayer", boxes={
        **CHINA, "deposit_amount": "60000", "first_day": first, "last_day": "2025-01-02", "interest_at_end": "2900"}))
    given.answers |= {"c.deposit_money_after": "left", "b.deposit_in_balance": False}
    done = compute_return(given)
    assert amounts(done)["2b"] == 421  # 3,000 / 7.129 = 420.82, of the account alone
    assert [n["counted"] for n in notes(done, "foreign_interest_in_two_parts") if n["document_id"] == "c"] == [[]]


def test_in_a_year_of_two_parts_a_balance_can_be_from_before():
    """600,000 yuan are 85,739 dollars, over 75,000. Form 8938 looks at the days as a resident only (its instructions, p. 8)."""
    given = in_two_parts((in_two_parts().residency.starting_date.isoformat(), "3000"))
    given.documents[-1].boxes |= {"highest_balance": "600000", "balance_december_31": "100000"}
    assert common.asked(given) == {("taxpayer", "foreign_accounts_over_day_limit")}
    given.answers["taxpayer.foreign_accounts_over_day_limit"] = False
    done = compute_return(given)
    assert "form_8938_under_limits" in common.notes(done) and "fbar_due" in common.notes(done)


# ── who is no resident ───────────────────────────────────────────────────────
def test_every_code_of_this_part_is_on_the_lists():
    from taxfill_core.compute_return import all_questions

    assert foreign_interest.ANSWERS - {"foreign_accounts"} <= set(all_questions())
    assert set(foreign_interest.DOCUMENTS) == foreign_papers.KINDS
