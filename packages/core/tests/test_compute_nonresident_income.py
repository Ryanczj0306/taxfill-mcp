"""nonresident_income: Schedule NEC, treaty rates, the 183-day rule. Figures are worked by hand. All data is invented."""
from decimal import Decimal

import pytest
from test_compute_nonresident import (  # noqa: F401 - the fixture works by being imported
    _read_the_law_once,
    amounts,
    codes,
    facts,
    left_open,
    noted,
    person,
    slip,
    w2,
)

from taxfill_core.compute_return import FactDocument, OutOfScope, compute_return


def doc(kind, id_="d", **boxes):
    return FactDocument(id=id_, kind=kind, payer="Example Broker", boxes={k.removeprefix("b"): v for k, v in boxes.items()})


def dividends(**boxes):
    return doc("1099-DIV", **boxes)


US = {"dividends_from_us_companies": True}
CLAIM = {**US, "treaty_investment_rates": "claim"}


def test_dividends_on_a_1099_whole_form():
    # Schedule NEC line 1a at China's 10%: 1,000.50 + 500.50 = 1,501 x 10% = 150.10 -> 150. The 100 withheld is on line
    # 25b. Qualified dividends get no lower rate here. No job, so lines 1a to 22 are blank.
    done = compute_return(facts("China", dividends(b1a="1000.50", b1b="900", b4="100"),
                                doc("1099-DIV", "e", b1a="500.50"), **CLAIM))
    assert amounts(done, "sched_nec") == {"1a.a": 1501, "13a": 1501, "14a": 150, "15": 150}
    assert amounts(done) == {"23a": 150, "23d": 150, "24": 150, "25b": 100, "25d": 100, "33": 100, "37": 50}
    assert done.scope_id == "nonresident_income" and "payer_form_depends_on_status" in noted(done)


@pytest.mark.parametrize("next_year, code", [
    ("nonresident", "payer_treated_as_us_person"), ("resident", "payer_form_fits_now"), (None, "payer_form_depends_on_status")])
def test_the_form_for_the_payer_goes_by_the_status_of_today(next_year, code):
    # Instructions for Form W-8BEN (Rev. October 2021): "Do not use Form W-8BEN if ... You are a U.S. citizen ... or other U.S.
    # person, including a resident alien individual. Instead, use Form W-9".
    who = person("China").model_copy(update={"next_year": next_year})
    done = compute_return(facts("China", dividends(b1a="1000"), residency=who, **CLAIM))
    assert {n for n in noted(done) if n.startswith("payer_")} == {code}


@pytest.mark.parametrize("country,answers,column,tax,rate", [
    ("China", {**US, "treaty_investment_rates": "do_not_claim"}, "c", 300, None),
    ("Brazil", US, "c", 300, None), ("India", CLAIM, "d", 250, "25"), ("South Korea", CLAIM, "b", 150, None),
    ("Canada", CLAIM, "b", 150, None), ("Mexico", CLAIM, "a", 100, None),
])
def test_the_rate_on_1000_of_dividends(country, answers, column, tax, rate):
    done = compute_return(facts(country, dividends(b1a="1000"), **answers))
    assert amounts(done, "sched_nec") == {f"1a.{column}": 1000, f"13{column}": 1000, f"14{column}": tax, "15": tax}
    assert done.entries.get("sched_nec", {}).get("d.rate") == rate


def test_a_treaty_rate_nobody_decided_on():
    # 1,000 x 30%, as without the claim, and the note names the question.
    done = compute_return(facts("China", dividends(b1a="1000"), **US))
    assert amounts(done, "sched_nec")["15"] == 300 and "treaty_rates_not_claimed" not in noted(done)
    assert left_open(done) == {"treaty_not_claimed": ["taxpayer.treaty_investment_rates"]}
    # Wages and dividends: one note for both questions.
    both = compute_return(facts("China", w2(b1="30000", b2="2000"), dividends(b1a="1000"), **US))
    assert left_open(both) == {"treaty_not_claimed": ["taxpayer.treaty_exemption", "taxpayer.treaty_investment_rates"]}


def test_wages_and_dividends_together():
    # Wages as in test_compute_nonresident: tax 4,421 on 40,000 less 1,200 of state tax. Dividends 1,000 x 30% = 300.
    got = amounts(compute_return(facts("Brazil", w2(b1="40000", b2="4500", b17="1200"), dividends(b1a="1000"), **US)))
    assert (got["9"], got["16"], got["22"], got["23a"], got["24"], got["37"]) == (40000, 4421, 4421, 300, 4721, 221)


def test_a_1042_s():
    # Korea, interest 12%: 1,000 -> 120, all withheld. Copyright royalties 10%: 500 -> 50, 150 withheld at 30%.
    done = compute_return(facts(
        "South Korea", slip("i", b1="01", b2="1000", b3b="12.00", b7a="120"), slip("r", b1="12", b2="500", b7a="150"),
        treaty_investment_rates="claim"))
    assert amounts(done, "sched_nec") == {
        "2c.d": 1000, "5a": 500, "13a": 500, "13d": 1000, "14a": 50, "14d": 120, "15": 170}
    assert (amounts(done)["25g"], done.outcome.kind, done.outcome.amount) == (270, "refund", 100)


def test_the_credit_of_a_1042_s_is_box_10():
    # f1042s: "10 Total withholding credit (combine boxes 7a, 8, and 9)"; i1040nr (2025), p. 22, Line 25g: "The withholding credit
    # should be shown in box 10". Dividends 1,000 x 30% = 300 of tax in each case.
    def outcome(**boxes):
        done = compute_return(facts("Brazil", slip(b1="06", b2="1000", b3b="30.00", **boxes)))
        assert amounts(done)["24"] == 300
        return amounts(done).get("25g"), done.outcome.kind, done.outcome.amount

    assert outcome(b7a="300") == (300, "even", 0)
    assert outcome(b7a="400", b10="300") == (300, "even", 0)            # 100 repaid in the year (box 9): no credit for it
    assert outcome(b7a="100", b10="300") == (300, "even", 0)            # 200 withheld by another agent (box 8)
    assert outcome(b7a="300", b10="0") == (None, "owed", 300)           # all of it repaid
    # Box 10 is filled in on every form, so an empty one was not typed yet: it is asked for and never taken from box 7a.
    given = facts("Brazil", FactDocument(id="s", kind="1042-S", boxes={"1": "06", "2": "1000", "7a": "300"}))
    with pytest.raises(OutOfScope) as asked:
        compute_return(given)
    assert [(p.code, p.params) for p in asked.value.problems] == [("document_box_missing", {"document_id": "s", "box": "10"})]
    assert codes(facts("Brazil", slip(b1="06", b2="1000", b7a="300", b10="-300"))) == {"negative_amount"}


def test_interest_a_treaty_frees():
    # i1040nr p. 19: on line 1k and Schedule OI, but on Schedule NEC column (d) at 0% when tax was withheld.
    done = compute_return(facts("Canada", slip(b1="1", b2="700", b3a="04"), treaty_investment_rates="claim"))
    assert amounts(done)["1k"] == 700 and "sched_nec" not in done.forms and done.outcome.kind == "even"
    done = compute_return(facts("Canada", slip(b1="1", b2="700", b7a="210"), treaty_investment_rates="claim"))
    assert amounts(done, "sched_nec") == {"2c.d": 700, "13d": 700, "14d": 0, "15": 0}
    assert done.entries["sched_nec"] == {"d.rate": "0"} and done.outcome.amount == 210 and "1k" not in amounts(done)
    # Withheld by another agent (box 8), so box 7a is 0 and box 10 is not; and withheld here and repaid in the year (box 9).
    for paid, credit in (("0", "70"), ("70", "0")):
        done = compute_return(facts("Canada", slip(b1="1", b2="700", b3a="04", b7a=paid, b10=credit), treaty_investment_rates="claim"))
        assert amounts(done, "sched_nec") == {"2c.d": 700, "13d": 700, "14d": 0, "15": 0} and "1k" not in amounts(done)
    assert codes(facts("China", slip(b1="1", b2="700", b3a="04"), treaty_investment_rates="claim")) == {"facts_contradict"}
    # The payer shows it as exempt by treaty: only the person's own claim says whether 30% is due on it.
    assert codes(facts("Canada", slip(b1="1", b2="700", b3a="04"))) == {"treaty_investment_rates"}


def test_interest_that_is_not_taxed():
    bank = doc("1099-INT", b1="400", b4="40")
    done = compute_return(facts("Brazil", bank, interest_from_bank_deposits=True))
    assert amounts(done) == {"24": 0, "25b": 40, "25d": 40, "33": 40, "34": 40, "35a": 40} and "interest_not_taxed" in noted(done)
    assert codes(facts("Brazil", bank)) == {"interest_from_bank_deposits"}
    assert codes(facts("Brazil", bank, interest_from_bank_deposits=False)) == {"interest_not_covered"}
    assert codes(facts("Brazil", doc("1099-INT", b3="400"), foreign_status_certified=False)) == {"interest_not_covered"}
    assert compute_return(facts("Brazil", slip(b1="29", b2="80", b3a="02"))).outcome.kind == "even"


# ── gains ────────────────────────────────────────────────────────────────────
GAIN = doc("1099-B", "g", b1a="100 sh EXMP", b1b="01/05/2024", b1c="03/04/2025", b1d="5000", b1e="2500")
LOSS = doc("1099-B", "l", b1c="06/02/2025", b1d="1000", b1e="1500")


def there(days):
    """Here from January 1 for ``days`` days: a student's days never make a resident, but they count for gains."""
    return person("Brazil", days=(139, 366, days), stays=None)


def test_gains_of_a_student_here_all_year():
    # 5,000 - 2,500 = 2,500 gain, less the 500 loss = 2,000 x 30% = 600.
    done = compute_return(facts("Brazil", GAIN, LOSS, tax_home_in_us=True))
    assert amounts(done, "sched_nec") == {
        "9c": 2000, "13c": 2000, "14c": 600, "15": 600, "16.row1.d": 5000, "16.row1.e": 2500, "16.row1.g": 2500,
        "16.row2.d": 1000, "16.row2.e": 1500, "16.row2.f": 500, "17f": 500, "17g": 2500, "18": 2000}
    assert done.entries["sched_nec"] == {"16.row1.a": "100 sh EXMP", "16.row1.b": "01/05/2024", "16.row1.c": "03/04/2025",
                                         "16.row2.c": "06/02/2025"}


def test_shares_that_vested_as_pay():
    # Sold for 20,000 on the day they vested; box 1e prints 0. The 20,000 are pay on the Form W-2 already: no gain, and not
    # 30% of 20,000 = 6,000.
    rsu = doc("1099-B", "s", b1a="100 sh EXMP", b1b="05/05/2025", b1c="05/05/2025", b1d="20000", b1e="0")
    given = facts("Brazil", rsu, sold_employer_stock=True, tax_home_in_us=True)
    assert codes(given) == {"share_source"}
    given.answers |= {"s.share_source": "rsu", "s.adjusted_cost": Decimal(20000), "s.taxed_as_pay": Decimal(20000),
                      "s.grant_work_abroad": False}
    done = compute_return(given)
    assert done.outcome.amount == 0 and "no_net_gain" in noted(done)
    given.answers["s.adjusted_cost"] = Decimal(15000)
    assert compute_return(given).outcome.amount == 1500


def test_the_183_day_rule():
    done = compute_return(facts("Brazil", GAIN, residency=there(182)))
    assert "sched_nec" not in done.forms and "gains_not_taxed_under_183_days" in noted(done)
    assert codes(facts("Brazil", GAIN, residency=there(183))) == {"tax_home_in_us"}
    done = compute_return(facts("Brazil", GAIN, residency=there(183), tax_home_in_us=True))
    assert done.outcome.amount == 750  # 2,500 x 30%
    done = compute_return(facts("Brazil", GAIN, tax_home_in_us=False))
    assert done.outcome.amount == 0 and "gains_not_from_us_sources" in noted(done)
    assert "no_net_gain" in noted(compute_return(facts("Brazil", LOSS)))


def test_a_sale_of_another_year():
    # i1040nr (2025) p. 43, category 4: gains "during 2025". 5,000 of 2024 is on no 2025 line; it was taxed 1,500.
    old = doc("1099-B", "o", b1c="06/03/2024", b1d="9000", b1e="4000")
    assert codes(facts("Brazil", old, tax_home_in_us=True)) == {"sale_in_another_year"}
    assert codes(facts("Brazil", old, residency=there(100))) == {"sale_in_another_year"}
    for said, code in ((None, "document_box_missing"), ("VARIOUS", "box_not_readable"), ("June", "box_not_readable")):
        undated = doc("1099-B", "o", b1d="9000", b1e="4000", **({"b1c": said} if said else {}))
        assert codes(facts("Brazil", undated, tax_home_in_us=True)) == {code}


def test_treaties_and_gains():
    # China leaves the gain at 30% but lowers dividends, so the two rates stand side by side: 600 x 10% + 2,500 x 30%.
    done = compute_return(facts("China", GAIN, dividends(b1a="600"), tax_home_in_us=True, **CLAIM))
    assert (amounts(done, "sched_nec")["14a"], amounts(done, "sched_nec")["14c"], done.outcome.amount) == (60, 750, 810)
    assert compute_return(facts("China", GAIN, tax_home_in_us=True)).outcome.amount == 750  # nothing to claim, no question
    assert codes(facts("Mexico", GAIN, tax_home_in_us=True, treaty_investment_rates="claim")) == {
        "treaty_gain_exemption_not_covered"}


# ── refusals ─────────────────────────────────────────────────────────────────
def test_refusals():
    assert codes(facts("Brazil", dividends(b1a="10"), dividends_from_us_companies=False)) == {"dividend_source_not_covered"}
    assert codes(facts("Brazil", dividends(b1a="10", b2a="5"), **US)) == {"box_not_covered"}
    assert codes(facts("Brazil", doc("1099-B", b1c="03/04/2025", b1d="10"), tax_home_in_us=True)) == {"document_box_missing"}
    sales = [doc("1099-B", str(i), b1c="03/04/2025", b1d=str(10 + i), b1e="1") for i in range(6)]
    assert codes(facts("Brazil", *sales, tax_home_in_us=True)) == {"too_many_sales"}
    royalty = doc("1099-MISC", b2="100")
    assert codes(facts("Brazil", royalty)) == {"royalty_type"}
    assert codes(facts("Brazil", royalty, royalty_type="other")) == {"royalty_not_covered"}
    assert codes(facts("Canada", royalty, royalty_type="industrial", treaty_investment_rates="claim")) == {
        "treaty_rate_not_covered"}
    assert amounts(compute_return(facts("Brazil", royalty, royalty_type="film_tv")), "sched_nec")["4c"] == 100
