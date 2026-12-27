"""Shares from an employer: which question comes when, what a paper settles, and every refusal. All data is invented; the whole
returns are in test_hand_cases_stock.py."""
from decimal import Decimal as D
from itertools import product
from pathlib import Path

import pytest

from taxfill_core import calc, form_8949, schedule_b, schedule_d
from taxfill_core.compute import employer_stock, engine
from taxfill_core.compute.questions import QUESTIONS, SHARE_ANSWERS, read_answer
from taxfill_core.compute_return import FactDocument, OutOfScope, Residency, compute_return
from test_compute_common import NUMBERS, amounts, facts, w2
from test_compute_nonresident_income import facts as of_a_nonresident


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    for module in (calc, form_8949, schedule_b, schedule_d):
        for name in ("load_knowledge", "_load_federal"):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, lambda *a, **k: engine.law(2025))


def sold(price="12000", cost="0", came="03/14/2025", gone="06/03/2025", short=True, what="100 sh Example Corp", **boxes):
    """A sale that the broker reported to the IRS without the cost."""
    return ("1099-B", "taxpayer", {"1a": what, "1b": came, "1c": gone, "1d": price, "1e": cost, "5": True, "12": False,
                                   "2_short_term" if short else "2_long_term": True,
                                   **{k.removeprefix("b"): v for k, v in boxes.items()}})


def espp(**boxes):
    """Form 3922: 100 shares bought for 85 each, worth 110 on the first day and 100 on that of the purchase."""
    return ("3922", "taxpayer", {"1": "01/02/2025", "2": "06/30/2025", "3": "110", "4": "100", "5": "85", "6": "100", "7": "",
                                 "8": "93.5", "corporation_name": "Example Corp", **{k.removeprefix("b"): v for k, v in boxes.items()}})


def iso(**boxes):
    """Form 3921: 100 shares for 40 each, worth 90 on the day the option was used."""
    return ("3921", "taxpayer", {"1": "02/01/2023", "2": "03/14/2025", "3": "40", "4": "90", "5": "100",
                                 "transferor_name": "Example Corp", **{k.removeprefix("b"): v for k, v in boxes.items()}})


def given(*documents, wages=w2("100000", "15000"), unknown=(), told=True, **about):
    """``about``: the answers about the first sale. The Form W-2 is d0, the first sale d1."""
    found = facts(wages, *documents, sales_adjustments=False, foreign_trust=False, sold_employer_stock=told, **NUMBERS,
                  unknown=[f"d1.{q}" for q in unknown])
    found.answers |= {f"d1.{k}": D(str(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) else v for k, v in about.items()}
    return found


def came(**days):
    """The answer about other shares: came(d0505=40) is 40 shares on May 5, 2025."""
    return [{"day": f"2025-{day[1:3]}-{day[3:]}", "shares": str(n)} for day, n in days.items()]


def problems(found):
    with pytest.raises(OutOfScope) as stopped:
        compute_return(found)
    return stopped.value.problems


def codes(found):
    """A question by its name, any other problem by its code."""
    return {p.params["question"] if p.code == "question_open" else p.code for p in problems(found)}


def row(done, form="f8949", part="short"):
    lines, words = amounts(done, form), done.entries.get(form, {})
    return {c: lines.get(f"{part}_term.1.row01.{c}", words.get(f"{part}_term.1.row01.{c}")) for c in "defgh"}


def noted(done):
    return {n.code: n.params for n in done.notes}


RSU = {"share_source": "rsu", "adjusted_cost": 12000, "taxed_as_pay": 12000}


# ── asked, and not asked ─────────────────────────────────────────────────────
def test_who_has_no_shares_of_an_employer_gets_one_question_and_no_other():
    found = given(sold(cost="9000", b12=True, b5=False), told=None)
    assert codes(found) == {"sold_employer_stock"}
    found.answers["taxpayer.sold_employer_stock"] = False
    done = compute_return(found)
    assert amounts(done)["7a"] == 3000 and not {n for n in noted(done) if "share" in n}


def test_a_paper_of_a_plan_settles_the_first_question():
    for paper in (espp(), iso()):
        assert "sold_employer_stock" not in codes(given(sold(what="Other Inc"), paper, told=None))
    labelled = w2("100000", "15000")
    labelled[2]["14a"] = "RSU 12000"
    assert codes(given(sold(), wages=labelled, told=None)) == {"share_source"}


def test_one_question_after_the_other_and_box_14_settles_the_last():
    assert codes(given(sold())) == {"share_source"}
    assert codes(given(sold(), share_source="rsu")) == {"adjusted_cost"}
    assert codes(given(sold(), share_source="rsu", adjusted_cost=12000)) == {"taxed_as_pay"}
    labelled = w2("100000", "15000")
    labelled[2]["14a"] = "RSU 12000"
    done = compute_return(given(sold(), wages=labelled, share_source="rsu", adjusted_cost=12000))
    assert row(done) == {"d": 12000, "e": 12000, "f": "B", "g": 0, "h": 0} and noted(done)["share_cost"]["pay"] == 12000


def test_shares_bought_on_the_market_keep_the_cost_of_the_broker():
    done = compute_return(given(sold(cost="9000"), share_source="own_money"))
    assert amounts(done)["7a"] == 3000 and row(done)["e"] == 9000 and "share_cost" not in noted(done)


def test_without_the_page_of_the_broker_the_value_of_a_share_is_asked():
    # 100 shares at 110 on the day, one of them two by the sale: 110 / 2 x 100 = 5,500.
    said = {"share_source": "rsu", "taxed_as_pay": 11000}
    assert codes(given(sold(), unknown=["adjusted_cost"], **said)) == {"share_value", "share_split"}
    done = compute_return(given(sold(), unknown=["adjusted_cost"], share_value=110, share_split=2, **said))
    assert row(done)["e"] == 5500
    assert codes(given(sold(what="Example Corp"), unknown=["adjusted_cost"], share_value=110, share_split=1, **said)) == {"share_count"}
    # Sold on the day they came: nothing can have been split.
    done = compute_return(given(sold(gone="03/14/2025"), unknown=["adjusted_cost"], share_value=119.5, taxed_as_pay=11950, share_source="rsu"))
    assert row(done)["h"] == 50


def test_a_price_far_below_the_value_can_be_a_split():
    done = compute_return(given(sold(price="4000"), unknown=["adjusted_cost"], share_source="rsu", share_value=120, share_split=1,
                                taxed_as_pay=12000, replacement_shares=[]))
    assert noted(done)["share_price_fell_or_split"] == {"document_id": "d1", "value": "120", "price": "40.00"}


def test_other_shares_are_asked_about_only_beside_a_loss():
    said = {**RSU, "adjusted_cost": 12500, "taxed_as_pay": 12500}
    assert codes(given(sold(), **said)) == {"replacement_shares"}
    done = compute_return(given(sold(), replacement_shares=[], **said))
    assert amounts(done)["7a"] == -500 and noted(done)["share_loss_rests_on_answer"] == {
        "document_id": "d1", "amount": 500, "first": "2025-05-04", "last": "2025-07-03"}
    assert codes(given(sold(), replacement_shares=came(d0520=40), **said)) == {"replacement_in_ira"}
    done = compute_return(given(sold(), replacement_shares=came(d0520=40), replacement_in_ira=False, **said))
    assert row(done) == {"d": 12000, "e": 12500, "f": "BW", "g": 200, "h": -300}  # 500 x 40 / 100
    assert noted(done)["wash_sale_keep"] == {"document_id": "d1", "amount": 200, "shares": "40", "days": 81}


def test_a_total_of_many_lots():
    total = sold(came="VARIOUS", gone="VARIOUS")
    assert codes(given(total, **RSU)) == {"loss_in_a_lot"}
    done = compute_return(given(total, loss_in_a_lot=False, **RSU))
    assert "list_of_lots_needed" in noted(done) and row(done)["f"] == "BM"
    assert codes(given(total, loss_in_a_lot=True, **RSU)) == {"lot_with_a_loss_in_a_total"}
    # A total that lost money has a lot that did, whatever the answer is.
    assert codes(given(total, loss_in_a_lot=False, **{**RSU, "adjusted_cost": 13000, "taxed_as_pay": 13000})) == {"lot_with_a_loss_in_a_total"}


def test_one_sale_whose_first_day_is_empty_is_no_total():
    found = problems(given(sold(came=""), loss_in_a_lot=False, **RSU))
    assert ("document_box_missing", "1b") in {(p.code, p.params.get("box")) for p in found}


# ── a purchase plan ──────────────────────────────────────────────────────────
ESPP = dict(price="12000", cost="8500", came="06/30/2025", gone="10/01/2025")


def test_a_purchase_plan_with_its_form():
    # Sold too early: 100 x (100 - 85) = 1,500 of pay. On no Form W-2, so on Schedule 1 line 8k.
    assert codes(given(sold(**ESPP), espp())) == {"taxed_as_pay"}
    done = compute_return(given(sold(**ESPP), espp(), taxed_as_pay=0))
    assert amounts(done, "sched_1") == {"8k": 1500, "9": 1500, "10": 1500} and amounts(done)["9"] == 100000 + 1500 + 2000
    assert row(done)["e"] == 10000 and noted(done)["share_pay_added"] == {"documents": ["d1"], "amount": 1500}
    labelled = w2("101500", "15000")
    labelled[2].update({"5": "100000", "3": "100000", "4": "6200", "6": "1450", "14a": "ESPP DISQ 1500"})
    done = compute_return(given(sold(**ESPP), espp(), wages=labelled))
    assert not amounts(done, "sched_1") and row(done)["e"] == 10000


def test_a_yes_that_the_boxes_of_the_w2_contradict():
    """This pay is never in box 5: with box 1 no higher than box 5 it cannot be in box 1."""
    assert codes(given(sold(**ESPP), espp(), taxed_as_pay=1500)) == {"share_pay_over_w2"}
    raised = w2("101500", "15000")
    raised[2].update({"5": "100000", "3": "100000", "4": "6200", "6": "1450"})
    assert not amounts(compute_return(given(sold(**ESPP), espp(), wages=raised, taxed_as_pay=1500)), "sched_1")
    assert noted(compute_return(given(sold(**ESPP), espp(), wages=raised, taxed_as_pay=0)))["share_pay_may_be_on_w2"]["amount"] == 1500


def test_a_purchase_plan_without_its_form():
    assert codes(given(sold(**ESPP), share_source="espp")) == {"plan_under_423"}
    said = {"share_source": "espp", "plan_under_423": True}
    assert codes(given(sold(**ESPP), **said)) == {"adjusted_cost"}
    assert codes(given(sold(**ESPP), unknown=["adjusted_cost"], **said)) == {"document_missing"}
    done = compute_return(given(sold(**ESPP), adjusted_cost=10000, taxed_as_pay=0, **said))
    assert amounts(done, "sched_1")["8k"] == 1500
    # Outside section 423 the discount is pay of the day of the purchase, and the employer has to report it.
    outside = {"share_source": "espp", "plan_under_423": False, "adjusted_cost": 10000}
    assert codes(given(sold(**ESPP), taxed_as_pay=0, **outside)) == {"share_pay_not_on_w2"}
    assert codes(given(sold(**{**ESPP, "cost": "0"}), adjusted_cost=10000, **said)) == {"share_lots_apart"}


def test_box_8_is_worked_out_where_the_other_boxes_allow_it():
    # The price is 85% of the value on the day of the purchase, so the first day's price is 85% of 110. Held long enough.
    kept = dict(price="12000", cost="8500", came="06/30/2023", gone="10/01/2025", short=False)
    form = espp(b1="01/02/2023", b2="06/30/2023", b8="")
    done = compute_return(given(sold(**kept), form, taxed_as_pay=0))
    assert noted(done)["form_3922_box_8_worked_out"]["price"] == "93.50" and amounts(done, "sched_1")["8k"] == 1650  # 110 - 93.50
    unclear = [p for p in problems(given(sold(**kept), espp(b1="01/02/2023", b2="06/30/2023", b8="", b5="80", b3="120"), taxed_as_pay=0,
                                          share_source="espp", share_split=1))]
    assert ("document_box_missing", "8") in {(p.code, p.params.get("box")) for p in unclear}


# ── an incentive option ──────────────────────────────────────────────────────
ISO = dict(price="12000", cost="4000")


def test_an_incentive_option_sold_in_the_year():
    # 100 x (90 - 40) = 5,000 of pay; the sale brought more than the shares were worth.
    assert codes(given(sold(**ISO), iso())) == {"incentive_shares_kept", "taxed_as_pay"}
    done = compute_return(_kept(False))
    assert amounts(done, "sched_1")["8k"] == 5000 and row(done)["e"] == 9000 and row(done)["h"] == 3000
    assert codes(_kept(True)) == {"incentive_shares_kept_not_covered"}


def _kept(answer, **more):
    found = given(sold(**{**ISO, **more}), iso(), taxed_as_pay=0)
    found.answers["taxpayer.incentive_shares_kept"] = answer
    return found


def test_an_incentive_option_refused():
    # The form says 100 shares and 60 were sold: some were kept, or a Form 1099-B has yet to come.
    some = {"what": "60 sh Example Corp", "cost": "2400"}
    assert "incentive_shares_kept_not_covered" in codes(_kept(True, **some))
    left = [p for p in problems(_kept(False, **some)) if p.code == "option_shares_not_all_sold"]
    assert [(p.kind, p.params["shares"], p.params["sold"]) for p in left] == [("missing", "100", "60")]
    before = sold(price="12000", cost="4000", came="03/14/2023", short=False)
    assert codes(given(before, share_source="incentive_option")) == {"incentive_shares_kept_not_covered"}
    assert codes(given(sold(**ISO), share_source="incentive_option")) == {"document_missing"}
    # The year may have ended with none sold, and the form alone cannot say that.
    for answer, wanted in ((None, "incentive_shares_kept"), (True, "incentive_shares_kept_not_covered"), (False, "option_shares_not_all_sold")):
        found = given(iso(), told=None)
        if answer is not None:
            found.answers["taxpayer.incentive_shares_kept"] = answer
        assert codes(found) == {wanted}


# ── every other refusal ──────────────────────────────────────────────────────
@pytest.mark.parametrize("code,about,sale", [
    ("share_source_not_covered", {"share_source": "other"}, {}),
    ("small_company_shares_not_covered", {**RSU, "small_company_shares": True}, {"came": "03/14/2018", "short": False}),
    ("loss_replaced_in_ira_not_covered", {**RSU, "replacement_shares": came(d0610=5), "replacement_in_ira": True}, {"price": "11000"}),
])
def test_a_refusal_names_the_sale_and_the_answer_behind_it(code, about, sale):
    found = problems(given(sold(**sale), **about))
    assert [(p.code, p.params["document_id"]) for p in found if p.kind == "out_of_scope"] == [(code, "d1")]


@pytest.mark.parametrize("code,about", [
    ("share_cost_not_shown", {"share_source": "rsu", "adjusted_cost": 0}),
    ("share_cost_not_shown", {"share_source": "rsu", "unknown": ["adjusted_cost", "share_value"]}),
    ("option_kind_not_clear", {"share_source": "option"}),
    ("section_83b_copy_needed", {**RSU, "share_source": "restricted_stock", "share_price_paid": 0, "section_83b_copy": "without_copy"}),
    ("share_pay_not_on_w2", {**RSU, "taxed_as_pay": 9000}),
])
def test_what_a_paper_or_an_answer_can_settle_is_missing_and_not_out_of_scope(code, about):
    assert [(p.code, p.kind, p.params["document_id"]) for p in problems(given(sold(), **about))] == [(code, "missing", "d1")]


def test_pay_put_off_by_section_83i_is_refused():
    wages = w2("100000", "15000")
    wages[2]["12a"] = "GG 5000"
    assert "deferred_share_pay_not_covered" in codes(given(sold(), wages=wages, **RSU))


def test_a_restricted_award_asks_for_the_election_and_an_rsu_does_not():
    said = {**RSU, "share_source": "restricted_stock"}
    assert codes(given(sold(), **said)) == {"section_83b_copy", "share_price_paid"}
    for answer in ("no", "with_copy"):
        assert row(compute_return(given(sold(), section_83b_copy=answer, share_price_paid=0, **said)))["e"] == 12000


def test_what_was_paid_is_asked_where_the_broker_does_not_say_it():
    """Of a value of 12,000 only what is over the price paid was pay (IRC 83(a)). Box 1e is 0, empty, or the right cost already."""
    said = {**RSU, "share_source": "restricted_stock", "section_83b_copy": "no", "taxed_as_pay": 9000}
    for cost in ("0", "", "12000"):
        assert codes(given(sold(cost=cost), **said)) == {"share_price_paid"}
        done = compute_return(given(sold(cost=cost), share_price_paid=3000, **said))
        note = noted(done)["share_cost"]
        assert (note["cost"], note["paid"], note["pay"]) == (12000, 3000, 9000)
    assert "share_price_paid" not in codes(given(sold(cost="3000"), **{**said, "taxed_as_pay": 0}))  # box 1e has it
    assert ("facts_contradict", "share_price_paid", "adjusted_cost") in contradicted(given(sold(), share_price_paid=12500, **said))
    option = {**said, "share_source": "option"}
    assert codes(given(sold(came="03/14/2024", short=False), **option)) == {"share_price_paid"}


# ── no sale without a word ───────────────────────────────────────────────────
@pytest.mark.parametrize("question", ["share_split", "share_count", "share_value"])
def test_no_answer_of_zero_leaves_the_cost_of_the_broker(question):
    """However a 0 gets there: the row never stands with a cost of 0 and without a word."""
    said = {"share_source": "rsu", "taxed_as_pay": 11000, "share_value": 110, "share_split": 1, "share_count": 100, question: 0}
    assert ("facts_contradict", question) in contradicted(given(sold(what="Example Corp"), unknown=["adjusted_cost"], **said))
    with pytest.raises(ValueError):
        read_answer(next(q for q in QUESTIONS if q.id == question), "0")


def test_whatever_the_answers_are_every_sale_is_worked_out_stands_or_has_a_problem():
    papers = {"none": (), "espp": (espp(),), "iso": (iso(),)}
    for name, paper in papers.items():
        for source, came, cost, count in product(("rsu", "restricted_stock", "option", "espp", "incentive_option", "own_money", "other"),
                                                 ("03/14/2025", "06/30/2025", "VARIOUS"), ("", "0", "8500"), ("100 sh ", "")):
            found = given(sold(came=came, cost=cost, gone="10/01/2025", what=f"{count}Example Corp"), *paper, share_source=source,
                          unknown=["adjusted_cost"], share_value=90, share_split=1, share_count=100, section_83b_copy="no", share_price_paid=0,
                          taxed_as_pay=0, plan_under_423=True, loss_in_a_lot=False, replacement_shares=[])
            check = engine.Check(found)
            sales = [d for d in found.documents if d.kind == "1099-B"]
            out = employer_stock.work(check, sales)
            assert check.problems or "d1" in out.sales or "d1" in out.plain, (name, source, came, cost, count)


# ── slips of typing ──────────────────────────────────────────────────────────
def test_a_cost_far_from_the_price_gets_a_note():
    """The total of the statement for one of its sales, or the cost of one share for all of them."""
    for cost, named in ((12500, False), (18000, True), (120, True), (1300, False)):
        done = compute_return(given(sold(), share_source="rsu", adjusted_cost=cost, taxed_as_pay=cost, replacement_shares=[]))
        assert ("share_cost_far_from_price" in noted(done)) == named, cost


def test_bought_on_the_market_beside_a_paper_of_the_same_day_and_company():
    bought = {**ESPP, "cost": "0"}
    assert ("facts_contradict", "share_source", "1b", "1e") in contradicted(given(sold(**bought), espp(), share_source="own_money"))
    assert ("facts_contradict", "share_source", "1e") in contradicted(given(sold(), share_source="own_money"))
    done = compute_return(given(sold(**{**ESPP, "cost": "9100"}), espp(), share_source="own_money"))  # a purchase of its own
    assert row(done)["e"] == 9100


# ── splits that the papers show ──────────────────────────────────────────────
def test_a_split_that_the_cost_of_the_broker_shows():
    # Ten shares of today for one of the form: 100 of them cost 850 and were worth 1,000.
    after = sold(**{**ESPP, "price": "1200", "cost": "850"})
    said = {"share_source": "espp", "taxed_as_pay": 0}
    assert ("facts_contradict", "share_split", "1e") in contradicted(given(after, espp(), share_split=1, **said))
    done = compute_return(given(after, espp(), share_split=10, **said))
    assert row(done)["e"] == 1000 and amounts(done, "sched_1")["8k"] == 150


def test_more_shares_sold_in_two_sales_than_the_form_has():
    two = [sold(**{**ESPP, "price": "7200", "cost": "0", "what": f"{n} sh Example Corp", "gone": day}) for n, day in ((60, "10/01/2025"), (70, "10/02/2025"))]
    said = {q: v for s in ("d1", "d2") for q, v in ((f"{s}.share_source", "espp"), (f"{s}.share_split", D(1)), (f"{s}.taxed_as_pay", D(0)))}
    found = given(*two, espp())
    found.answers |= said
    assert ("facts_contradict", "share_split", "1a") in contradicted(found)


def test_the_paper_of_the_same_company_is_the_one_that_counts():
    other = espp(b3="50", b4="40", b5="34", bcorporation_name="Other Inc")
    done = compute_return(given(sold(**{**ESPP, "cost": "0"}), other, espp(), share_source="espp", share_split=1, taxed_as_pay=0))
    assert row(done)["e"] == 10000


# ── a pay stub ───────────────────────────────────────────────────────────────
def test_the_boxes_worked_out_from_a_pay_stub_contradict_nothing():
    found = given(sold(**ESPP), espp(), taxed_as_pay=1500)
    assert codes(found) == {"share_pay_over_w2"}
    found.documents[0] = found.documents[0].model_copy(update={"projected": {"5": {}}})
    assert not amounts(compute_return(found), "sched_1")


# ── a wash sale and what the new shares have taken already ───────────────────
def several(*sales, **answers):
    """RSU sales d1, d2 ... whose cost and pay are the third of each; ``answers``: d1__replacement_shares=5."""
    found = given(*(s for s, _ in sales))
    for n, (_, cost) in enumerate(sales, 1):
        found.answers |= {f"d{n}.share_source": "rsu", f"d{n}.adjusted_cost": D(cost), f"d{n}.taxed_as_pay": D(cost)}
    found.answers |= {k.replace("__", "."): D(v) if type(v) is int else v for k, v in answers.items()}
    return found


def disallowed(done, rows):
    lines = amounts(done, "f8949")
    return [lines.get(f"short_term.1.row{n:02}.g", 0) for n in range(1, rows + 1)]


LOSS = dict(price="11000")


def test_the_same_new_shares_take_the_loss_of_one_sale_and_not_of_two():
    """"The acquisition of any share of stock ... which results in the nondeductibility of a loss ... shall be disregarded in
    determining the deductibility of any other loss" (26 CFR 1.1091-1(e)). 1,000 of loss on each lot of 100."""
    one_day = (sold(**LOSS, came="01/14/2025"), 12000), (sold(**LOSS, came="02/14/2025"), 12000)
    assert [p.params for p in problems(several(*one_day))] == [{"question": "replacement_shares", "person": "d1"}]
    done = compute_return(several(*one_day, d1__replacement_shares=came(d0610=100), d1__replacement_in_ira=False))
    assert disallowed(done, 2) == [1000, 0] and amounts(done)["7a"] == -1000
    done = compute_return(several(*one_day, d1__replacement_shares=came(d0610=120), d1__replacement_in_ira=False))
    assert disallowed(done, 2) == [1000, 200]


def test_what_was_said_for_one_sale_counts_for_the_other_too():
    """The days tell which new shares are in the 61 days of both sales. Nobody has to compare two numbers."""
    days = (sold(**LOSS, came="01/14/2025"), 12000), (sold(**LOSS, came="02/14/2025", gone="06/20/2025"), 12000)
    said = dict(d1__replacement_shares=came(d0610=50), d1__replacement_in_ira=False, d2__replacement_in_ira=False)
    for second, off in ((came(d0610=50), 0), ([], 0), (came(d0610=50, d0715=30), 300), (came(d0715=50), 500)):
        done = compute_return(several(*days, **said, d2__replacement_shares=second))
        assert disallowed(done, 2) == [500, off], second
        assert noted(done)["share_loss_rests_on_answer"]["amount"] == 1000 - off
    apart = [p for p in problems(several(*days, **said, d2__replacement_shares=came(d0610=60))) if p.code == "other_shares_differ"]
    assert [p.params for p in apart] == [{"document_id": "d2", "person": "d2", "other": "d1", "question": "replacement_shares", "date": "2025-06-10"}]
    outside = [p for p in problems(several(*days, **said, d2__replacement_shares=came(d0510=60))) if p.code == "other_shares_day_outside"]
    assert [(p.params["document_id"], p.params["date"], p.params["first"], p.params["last"]) for p in outside] == [
        ("d2", "2025-05-10", "2025-05-21", "2025-07-20")]


def test_a_loss_goes_into_shares_of_the_same_day_that_were_sold_later():
    """60 of 100 shares go at a loss within 30 days of the vesting day, the other 40 go in September."""
    first = sold(what="60 sh Example Corp", price="6600", came="05/20/2025", gone="06/03/2025")
    rest = sold(what="40 sh Example Corp", price="5200", came="05/20/2025", gone="09/30/2025")
    found = several((first, 7200), (rest, 4800), d1__replacement_shares=[], d1__split_after_sale=False)
    done = compute_return(found)
    lines = amounts(done, "f8949")
    assert lines["short_term.1.row01.g"] == 400  # 600 x 40 / 60
    assert lines["short_term.1.row02.e"] == 5200 and amounts(done)["7a"] == -200
    # The other way round nothing is left that could take it.
    found = several((rest, 4800), (sold(what="60 sh Example Corp", price="6600", came="05/20/2025", gone="10/10/2025"), 7200), d2__replacement_shares=[])
    assert disallowed(compute_return(found), 2) == [0, 0]


def test_the_days_of_the_other_shares_decide_where_the_loss_goes():
    """200 replaced, 2,000 of loss. "in accordance with the order of their acquisition (beginning with the earliest acquisition)"
    (26 CFR 1.1091-1(c)): what came before May 20 takes it before the lot that was sold in September."""
    later = sold(price="13500", came="05/20/2025", gone="09/30/2025"), 12000
    many = sold(what="200 sh Example Corp", price="22000", came="01/14/2025"), 24000
    said = dict(d1__replacement_in_ira=False, d1__split_after_sale=False)
    for others, cost in ((came(d0506=150, d0610=100), 12500), (came(d0610=250), 13000), (came(d0506=120, d0610=130), 12800)):
        done = compute_return(several(many, later, **said, d1__replacement_shares=others))
        assert amounts(done, "f8949")["short_term.1.row02.e"] == cost, others
        assert noted(done)["wash_sale_keep"]["amount"] == 2000 - (cost - 12000)


# ── shares that came first, and that no paper shows ──────────────────────────
def test_the_papers_never_settle_alone_that_no_other_shares_came_first():
    """100 shares are sold on May 20 with a loss of 1,000. The papers show 100 that came on June 10 and were sold in November. 100 more
    came on April 25 and were kept: they are the earliest, so the loss is theirs."""
    old, new = sold(price="4000", came="01/10/2025", gone="05/20/2025"), sold(price="4500", came="06/10/2025", gone="11/14/2025")
    assert codes(several((old, 5000), (new, 4100))) == {"replacement_shares"}
    done = compute_return(several((old, 5000), (new, 4100), d1__replacement_shares=came(d0425=100), d1__replacement_in_ira=False))
    assert amounts(done)["7a"] == 400 and noted(done)["wash_sale_keep"] == {"document_id": "d1", "amount": 1000, "shares": "100", "days": 130}
    done = compute_return(several((old, 5000), (new, 4100), d1__replacement_shares=[], d1__split_after_sale=False, d2__replacement_shares=[]))
    assert amounts(done)["7a"] == -600


def test_a_form_3922_takes_no_loss_before_shares_that_came_earlier():
    """20 kept shares of April 5 and 20 of a purchase plan of May 5. The loss of April 20 is the first, so it goes to those of April; the
    purchase of May is left for the loss of June 1. With the form and without it nothing counts."""
    one = sold(what="20 sh Example Corp", price="800", came="01/08/2025", gone="04/20/2025"), 1200
    two = sold(what="20 sh Example Corp", price="800", came="01/09/2025", gone="06/01/2025"), 1400
    paper = espp(b1="11/06/2024", b2="05/05/2025", b3="50", b4="50", b5="42.5", b6="20", b8="42.5")
    said = dict(d1__replacement_in_ira=False, d2__replacement_in_ira=False)
    with_form = several(one, two, **said, d1__replacement_shares=came(d0405=20), d2__replacement_shares=[])
    with_form.documents.append(with_form.documents[1].model_copy(update={"id": "p", "kind": "3922", "boxes": paper[2]}))
    without = several(one, two, **said, d1__replacement_shares=came(d0405=20, d0505=20), d2__replacement_shares=came(d0505=20))
    for found in (with_form, without):
        done = compute_return(found)
        assert disallowed(done, 2) == [400, 600] and amounts(done)["7a"] == 0


def test_shares_on_the_papers_are_not_to_be_said_again():
    """All is sold on June 2, and 20 more come on June 10. The question names the 60 of May 15 as counted, and the answer adds to them."""
    old, new = sold(price="4000", came="01/10/2025", gone="06/02/2025"), sold(
        what="60 sh Example Corp", price="2400", came="05/15/2025", gone="06/02/2025")
    found = several((old, 5000), (new, 2700), d1__replacement_shares=came(d0610=20), d1__replacement_in_ira=False)
    assert employer_stock.asked_about(found.documents, found.answers, "d1", "replacement_shares")["on_papers"] == [{"day": "2025-05-15", "shares": "60"}]
    done = compute_return(found)
    assert amounts(done)["7a"] == -1100 and noted(done)["wash_sale_keep"]["amount"] == 200


def test_new_shares_take_one_loss_also_where_a_loss_went_through_shares_that_were_sold():
    """The loss of May 26 goes into the lot of June 16. That one is sold with 600 of loss now, and the ten shares of July 1 take half of
    it. For the third sale nothing is left."""
    lots = [(sold(what="20 sh Example Corp", price="800", came=a, gone=b), c) for a, b, c in (
        ("01/08/2025", "05/26/2025", 1200), ("06/16/2025", "06/25/2025", 1000), ("03/10/2025", "07/03/2025", 1100))]
    said = {f"d{n}__replacement_in_ira": False for n in (1, 2, 3)} | {"d1__split_after_sale": False}
    done = compute_return(several(*lots, **said, d1__replacement_shares=[], d2__replacement_shares=came(d0701=10), d3__replacement_shares=came(d0701=10)))
    assert amounts(done)["7a"] == -600


def test_shares_that_were_gone_before_the_sale_replace_nothing():
    """40 shares come on June 2 and 15 of them go the same day for the tax. An old lot goes at a loss on June 10."""
    old, tax = sold(price="4000", came="01/10/2025", gone="06/10/2025"), sold(
        what="15 sh Example Corp", price="615", came="06/02/2025", gone="06/02/2025")
    done = compute_return(several((old, 5000), (tax, 615), d1__replacement_shares=came(d0602=25), d1__replacement_in_ira=False))
    assert amounts(done)["7a"] == -750 and noted(done)["wash_sale_keep"]["shares"] == "25"


def test_a_split_between_the_two_sales_stops():
    """10 shares go at a loss and 10 others come. After a split of ten for one, 50 on the later Form 1099-B are only five of them."""
    old = sold(what="10 sh Example Corp", price="4000", came="01/10/2025", gone="05/20/2025"), 5000
    new = sold(what="50 sh Example Corp", price="2250", came="06/10/2025", gone="11/14/2025"), 2050
    found = several(old, new, d1__replacement_shares=[])
    assert codes(found) == {"split_after_sale"}
    assert employer_stock.asked_about(found.documents, found.answers, "d1", "split_after_sale") == {"first": "2025-05-20", "last": "2025-11-14"}
    found.answers["d1.split_after_sale"] = True
    assert codes(found) == {"split_after_loss_not_covered"}


def test_a_lot_of_the_61_days_without_a_number_of_shares_is_asked_for_it():
    old, new = sold(price="4000", came="01/10/2025", gone="05/20/2025"), sold(what="Example Corp", price="4500", came="06/10/2025", gone="11/14/2025")
    assert codes(several((old, 5000), (new, 4100), d1__replacement_shares=[])) == {"share_count"}


# ── the days that a loss brings along ────────────────────────────────────────
def test_shares_that_take_over_a_long_time_are_long_term():
    """40 shares held for 16 months lose 480, and 40 new ones come a week later: "Your holding period for the new stock or securities
    includes the holding period of the stock or securities sold" (Pub. 550 (2025), ch. 4)."""
    old = sold(what="40 sh Example Corp", price="3520", came="11/15/2023", gone="03/10/2025", short=False), 4000
    new = sold(what="40 sh Example Corp", price="5200", came="03/17/2025", gone="10/20/2025"), 3400
    done = compute_return(several(old, new, d1__replacement_shares=[], d1__split_after_sale=False))
    assert row(done, part="long")["g"] == 480 and not amounts(done, "sched_d").get("7")
    lines, words = amounts(done, "f8949"), done.entries["f8949"]
    assert (lines["long_term.1.row02.e"], words["long_term.1.row02.f"], lines["long_term.1.row02.h"]) == (3880, "BT", 1320)
    assert amounts(done)["7a"] == 1320


def test_a_part_that_takes_over_a_long_time_has_a_row_of_its_own():
    """20 of the 50 new shares take the loss of 20 that were held for more than a year. 30 stay short-term."""
    old = sold(what="20 sh Example Corp", price="800", came="02/15/2024", gone="05/20/2025", short=False), 1000
    new = sold(what="50 sh Example Corp", price="2500", cost="100", came="06/02/2025", gone="11/10/2025", b12=True, b5=False), 2100
    done = compute_return(several(old, new, d1__replacement_shares=[], d1__split_after_sale=False, d2__replacement_shares=[]))
    here = [f for f in done.forms if f.startswith("f8949")]
    cells = {(f, n): v for f in here for n, v in amounts(done, f).items()} | {(f, n): v for f in here for n, v in done.entries[f].items()}
    short = {n[-1]: v for (f, n), v in cells.items() if n.startswith("short_term.1.row01")}
    long = [{c: cells.get((f, f"long_term.1.row{r:02}.{c}")) for c in "adefgh"} for f in here for r in (1, 2)]
    assert short == {"a": "30 sh Example Corp", "d": 1500, "e": 60, "f": "B", "g": -1200, "h": 240}
    assert {"a": "20 sh Example Corp", "d": 1000, "e": 40, "f": "BT", "g": -1000, "h": -40} in long  # 20 x 42 = 840, and 200 of loss
    assert amounts(done)["7a"] == 200


def test_a_gain_and_a_loss_that_does_not_count_stand_on_two_rows():
    """50 of 100 shares took a loss of 20 each and are sold 10 above their own value: 500 of gain, and 500 of loss that ten times fifty new
    shares take away. On one row it would be no loss at all."""
    old = sold(what="50 sh Example Corp", price="4000", came="01/10/2025", gone="05/20/2025"), 5000
    new = sold(price="10000", came="06/02/2025", gone="08/20/2025"), 9000
    done = compute_return(several(old, new, d1__replacement_shares=[], d1__split_after_sale=False,
                                  d2__replacement_shares=came(d0901=50), d2__replacement_in_ira=False))
    lines = amounts(done, "f8949")
    assert [(lines[f"short_term.1.row0{n}.e"], lines.get(f"short_term.1.row0{n}.g"), lines[f"short_term.1.row0{n}.h"]) for n in (2, 3)] == [
        (4500, 0, 500), (5500, 500, 0)]
    assert amounts(done)["7a"] == 500


def test_of_equal_lots_of_one_day_the_larger_loss_is_replaced_and_a_note_says_it():
    lots = [(sold(what="20 sh Example Corp", price="1200", came="03/17/2025", gone="07/15/2025"), 2000),
            (sold(what="20 sh Example Corp", price="1201", came="03/17/2025", gone="07/15/2025"), 1401)]
    for order in (lots, lots[::-1]):
        done = compute_return(several(*order, d1__replacement_shares=came(d0801=10), d1__replacement_in_ira=False))
        assert amounts(done)["7a"] == -600 and noted(done)["order_of_sales_can_matter"] == {"documents": ["d1", "d2"], "date": "2025-07-15"}
    done = compute_return(several(*lots, d1__replacement_shares=came(d0801=40), d1__replacement_in_ira=False))
    assert "order_of_sales_can_matter" not in noted(done)


def test_bought_shares_that_a_loss_went_to_are_looked_at_again():
    bought = sold(price="11500", cost="11200", came="05/20/2025", gone="09/30/2025", b12=True, b5=False)
    found = given(sold(**LOSS), bought, **RSU)
    found.answers |= {"d2.share_source": "own_money", "d1.replacement_shares": [], "d1.split_after_sale": False}
    assert [p.params["person"] for p in problems(found)] == ["d2"]  # 11,200 + 1,000 is a loss now
    found.answers["d2.replacement_shares"] = []
    assert amounts(compute_return(found))["7a"] == -700


def test_a_form_3922_whose_shares_are_all_sold_has_nothing_to_keep():
    assert "espp_purchase_not_taxed" not in noted(compute_return(given(sold(**ESPP), espp(), taxed_as_pay=0)))
    part = sold(**{**ESPP, "what": "60 sh Example Corp", "cost": "5100", "price": "7200"})
    assert "espp_purchase_not_taxed" in noted(compute_return(given(part, espp(), taxed_as_pay=0)))


def test_what_a_question_about_a_sale_names():
    days = (sold(**LOSS, came="01/14/2025"), 12000), (sold(**LOSS, came="02/14/2025", gone="06/20/2025"), 12000)
    found = several(*days, d1__replacement_shares=came(d0610=50))
    about = lambda id_, q: employer_stock.asked_about(found.documents, found.answers, id_, q)  # noqa: E731
    assert about("d1", "replacement_shares") == {"first": "2025-05-04", "last": "2025-07-03", "on_papers": []}
    assert about("d2", "replacement_in_ira") == {"first": "2025-05-21", "last": "2025-07-20"}
    assert about("d1", "taxed_as_pay") == {"year": 2025} and about("d0", "taxed_as_pay") == {}
    assert [p.params["amount"] for p in problems(given(sold(), share_source="rsu", adjusted_cost=12000)) if p.code == "question_open"] == [12000]


def test_what_a_note_says_beside_the_cost():
    """12,000 for 100 shares. With a form that shows less for them, with a price that is the whole cost, and with pay on line 8k."""
    done = noted(compute_return(given(sold(), wages=w2("100000", "15000", **{"b14a": "RSU 9000"}), **RSU)))
    assert done["share_pay_over_label"] == {"documents": ["d1"], "amount": 12000, "printed": 9000}
    assert (done["share_cost"]["each"], done["share_cost"]["on_return"]) == ("120.00", 0)
    assert "share_pay_over_label" not in noted(compute_return(given(sold(), wages=w2("100000", "15000", **{"b14a": "RSU 13000"}), **RSU)))
    paid = {**RSU, "share_source": "restricted_stock", "section_83b_copy": "no", "share_price_paid": 12000, "taxed_as_pay": 0}
    assert noted(compute_return(given(sold(), **paid)))["share_paid_is_whole_cost"] == {"document_id": "d1", "paid": 12000}
    assert "share_paid_is_whole_cost" not in noted(compute_return(given(sold(), **{**paid, "share_price_paid": 4000, "taxed_as_pay": 8000})))


def test_two_purchases_on_one_day_that_the_cost_does_not_tell_apart():
    papers = espp(), espp(b5="80")
    assert "share_paper_not_clear" in codes(given(sold(**{**ESPP, "cost": "0"}), *papers, share_source="espp"))
    done = compute_return(given(sold(**ESPP), *papers, taxed_as_pay=0))  # 100 x 85 is the first one
    assert row(done)["e"] == 10000


def test_losses_of_one_day_that_go_round_in_a_circle_are_refused():
    """Two lots come within the 30 days and go on one day at a loss, so each is new for the other one. With more new shares no text says
    where the loss ends."""
    lots = [(sold(what=f"{n} sh Example Corp", price=str(40 * n), came=a, gone="06/02/2025"), 50 * n) for n, a in ((60, "05/15/2025"), (100, "05/20/2025"))]
    found = several(*lots, d1__replacement_shares=came(d0615=200), d1__replacement_in_ira=False)
    assert codes(found) == {"wash_sale_chain_not_covered"}
    done = compute_return(several(*lots, d1__replacement_shares=[]))  # all are gone, so the whole loss counts
    assert amounts(done)["7a"] == -1600


def test_a_loss_goes_into_the_lot_that_was_sold_later_in_the_year():
    # Loss of 1,000 on 100 shares, 100 others came 14 days before the sale: their cost is 1,000 higher.
    later = sold(price="13500", cost="0", came="05/20/2025", gone="09/30/2025")
    found = given(sold(price="11000"), later, **RSU)
    found.answers |= {"d2.share_source": "rsu", "d2.adjusted_cost": D(12000), "d2.taxed_as_pay": D(12000)}
    found.answers |= {"d1.replacement_shares": [], "d1.split_after_sale": False}
    done = compute_return(found)
    lines = amounts(done, "f8949")
    assert (lines["short_term.1.row01.g"], lines["short_term.1.row01.h"]) == (1000, 0)
    assert (lines["short_term.1.row02.e"], lines["short_term.1.row02.h"]) == (13000, 500)
    assert amounts(done)["7a"] == 500 and "wash_sale_keep" not in noted(done)


# ── answers that a paper contradicts ─────────────────────────────────────────
def contradicted(found):
    return {(p.code, *p.params.get("questions", ()), *p.params.get("boxes", ())) for p in problems(found)}


def test_answers_that_the_papers_contradict():
    assert ("facts_contradict", "share_source", "1b", "1e") in contradicted(given(sold(**ESPP), espp(), share_source="rsu"))
    assert ("facts_contradict", "share_count", "1a") in contradicted(
        given(sold(), unknown=["adjusted_cost"], share_source="rsu", share_value=120, share_split=1, share_count=60, taxed_as_pay=12000))
    # The broker saw a wash sale of its own.
    assert ("facts_contradict", "replacement_shares", "1g") in contradicted(given(sold(price="11000", b1g="300"), **RSU, replacement_shares=[]))
    apart = [p for p in problems(given(sold(**ESPP), espp(), adjusted_cost=11000, taxed_as_pay=0)) if p.code == "share_costs_disagree"]
    assert [p.params for p in apart] == [{"document_id": "d1", "person": "d1", "adjusted": "11000.00", "worked": "10000.00"}]


def test_a_smaller_wash_sale_than_the_broker_counted_is_named():
    done = compute_return(given(sold(price="13000", b1g="700"), **RSU))
    assert row(done)["f"] == "BW" and row(done)["g"] == 0 and noted(done)["wash_sale_smaller_than_box_1g"] == {
        "document_id": "d1", "amount": 0, "printed": 700}


# ── work abroad ──────────────────────────────────────────────────────────────
def test_work_abroad_is_asked_of_whom_it_can_concern():
    for vested, first, asks in (("03/14/2024", "2025-01-10", True), ("03/14/2025", "2025-01-10", False)):
        found = given(sold(came=vested, short=False), **RSU)
        found.residency = Residency(status="resident", result={"inputs": {"first_us_entry": first, "visa_periods": [
            {"status": "H-1B", "start": first, "end": None}]}})
        assert ("grant_work_abroad" in (codes(found) if asks else set())) == asks
        if asks:
            found.answers["d1.grant_work_abroad"] = True
            assert "share_pay_from_abroad_not_covered" in codes(found)
        else:
            compute_return(found)


# ── a nonresident ────────────────────────────────────────────────────────────
def nonresident(*documents, **answers):
    return of_a_nonresident("Brazil", *documents, **answers)


def test_a_nonresident_in_the_first_year_is_asked_how_long_the_stay_was_meant_to_be():
    paper = FactDocument(id="s", kind="1099-B", payer="Example Broker", boxes=sold(cost="0", price="13000")[2])
    found = nonresident(paper, sold_employer_stock=True, tax_home_in_us=True)
    found.answers |= {"s.share_source": "rsu", "s.adjusted_cost": D(12000), "s.taxed_as_pay": D(12000), "s.grant_work_abroad": False}
    assert compute_return(found).outcome.amount == 300  # 30% of 1,000
    found.residency.result["inputs"]["first_us_entry"] = "2025-01-02"
    for period in found.residency.result["inputs"].get("visa_periods") or ():
        period["start"] = "2025-01-02"
    assert "stay_over_a_year" in codes(found)
    found.answers["taxpayer.stay_over_a_year"] = False
    assert codes(found) == {"stay_under_a_year_not_covered"}


def of_a_sale(id_, **how):
    return FactDocument(id=id_, kind="1099-B", payer="Example Broker", boxes=sold(**how)[2])


def test_a_loss_that_a_wash_sale_takes_away_lowers_no_other_gain_of_a_nonresident():
    papers = of_a_sale("s", price="11000"), of_a_sale("t", price="15000", came="01/06/2025", what="100 sh Other Inc")
    found = nonresident(*papers, sold_employer_stock=True, tax_home_in_us=True)
    for id_ in ("s", "t"):
        found.answers |= {f"{id_}.share_source": "rsu", f"{id_}.adjusted_cost": D(12000), f"{id_}.taxed_as_pay": D(12000),
                          f"{id_}.grant_work_abroad": False}
    assert codes(found) == {"replacement_shares"}
    found.answers["s.replacement_shares"] = []
    assert compute_return(found).outcome.amount == 600  # 30% of 3,000 - 1,000
    found.answers |= {"s.replacement_shares": came(d0610=50), "s.replacement_in_ira": False}
    done = compute_return(found)
    assert done.outcome.amount == 750 and amounts(done, "sched_nec")["17f"] == 500  # half of the loss is left


def test_a_nonresident_without_a_gain_is_not_asked_about_the_cost():
    """The cost can only go up, so there is no gain to tax."""
    found = nonresident(of_a_sale("s", price="9000", cost="9500"), sold_employer_stock=True, tax_home_in_us=True)
    assert codes(found) == {"share_source"}  # pay that no Form W-2 has can still be missing
    found.answers["s.share_source"] = "rsu"
    assert compute_return(found).outcome.amount == 0


def test_every_question_about_a_sale_is_in_this_file():
    text = Path(__file__).read_text(encoding="utf-8")
    assert [q for q in SHARE_ANSWERS if q not in text] == []
