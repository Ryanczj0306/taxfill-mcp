"""Shares from an employer: which question comes when, what a paper settles, and every refusal. All data is invented; the whole
returns are in test_hand_cases_stock.py."""
from decimal import Decimal as D
from pathlib import Path

import pytest

from taxfill_core import calc, form_8949, schedule_b, schedule_d
from taxfill_core.compute import engine
from taxfill_core.compute.questions import SHARE_ANSWERS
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
                                taxed_as_pay=12000, replacement_shares=0))
    assert noted(done)["share_price_fell_or_split"] == {"document_id": "d1", "value": "120", "price": "40.00"}


def test_other_shares_are_asked_about_only_beside_a_loss():
    said = {**RSU, "adjusted_cost": 12500, "taxed_as_pay": 12500}
    assert codes(given(sold(), **said)) == {"replacement_shares"}
    done = compute_return(given(sold(), replacement_shares=0, **said))
    assert amounts(done)["7a"] == -500 and noted(done)["share_loss_rests_on_answer"] == {
        "document_id": "d1", "amount": 500, "first": "2025-05-04", "last": "2025-07-03"}
    assert codes(given(sold(), replacement_shares=40, **said)) == {"replacement_in_ira"}
    done = compute_return(given(sold(), replacement_shares=40, replacement_in_ira=False, **said))
    assert row(done) == {"d": 12000, "e": 12500, "f": "BW", "g": 200, "h": -300}  # 500 x 40 / 100
    assert noted(done)["wash_sale_keep"] == {"document_id": "d1", "amount": 200, "shares": "40", "days": 81}


def test_a_total_of_many_lots():
    total = sold(came="VARIOUS", gone="VARIOUS")
    assert codes(given(total, **RSU)) == {"loss_in_a_lot"}
    done = compute_return(given(total, loss_in_a_lot=False, **RSU))
    assert "list_of_lots_needed" in noted(done) and row(done)["f"] == "BM"
    assert codes(given(total, loss_in_a_lot=True, **RSU)) == {"lot_with_a_loss_in_a_total"}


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
    # The form says 100 shares and 60 were sold, whatever the answer is.
    assert "incentive_shares_kept_not_covered" in codes(_kept(False, what="60 sh Example Corp", cost="2400"))
    before = sold(price="12000", cost="4000", came="03/14/2023", short=False)
    assert codes(given(before, share_source="incentive_option")) == {"incentive_shares_kept_not_covered"}
    assert codes(given(sold(**ISO), share_source="incentive_option")) == {"document_missing"}
    assert "incentive_shares_kept_not_covered" in codes(given(iso(), told=None))  # used in the year, and nothing was sold


# ── every other refusal ──────────────────────────────────────────────────────
@pytest.mark.parametrize("code,about,sale", [
    ("share_source_not_covered", {"share_source": "other"}, {}),
    ("share_cost_not_shown", {"share_source": "rsu", "adjusted_cost": 0}, {}),
    ("share_cost_not_shown", {"share_source": "rsu", "unknown": ["adjusted_cost", "share_value"]}, {}),
    ("option_kind_not_clear", {"share_source": "option"}, {}),
    ("section_83b_copy_needed", {**RSU, "share_source": "restricted_stock", "section_83b_copy": "without_copy"}, {}),
    ("share_pay_not_on_w2", {**RSU, "taxed_as_pay": 9000}, {}),
    ("small_company_shares_not_covered", {**RSU, "small_company_shares": True}, {"came": "03/14/2018", "short": False}),
    ("loss_replaced_in_ira_not_covered", {**RSU, "replacement_shares": 5, "replacement_in_ira": True}, {"price": "11000"}),
])
def test_a_refusal_names_the_sale_and_the_answer_behind_it(code, about, sale):
    found = problems(given(sold(**sale), **about))
    assert [(p.code, p.params["document_id"]) for p in found if p.kind == "out_of_scope"] == [(code, "d1")]


def test_pay_put_off_by_section_83i_is_refused():
    wages = w2("100000", "15000")
    wages[2]["12a"] = "GG 5000"
    assert "deferred_share_pay_not_covered" in codes(given(sold(), wages=wages, **RSU))


def test_a_restricted_award_asks_for_the_election_and_an_rsu_does_not():
    said = {**RSU, "share_source": "restricted_stock"}
    assert codes(given(sold(), **said)) == {"section_83b_copy"}
    for answer in ("no", "with_copy"):
        assert row(compute_return(given(sold(), section_83b_copy=answer, **said)))["e"] == 12000


def test_two_purchases_on_one_day_that_the_cost_does_not_tell_apart():
    papers = espp(), espp(b5="80")
    assert "share_paper_not_clear" in codes(given(sold(**{**ESPP, "cost": "0"}), *papers, share_source="espp"))
    done = compute_return(given(sold(**ESPP), *papers, taxed_as_pay=0))  # 100 x 85 is the first one
    assert row(done)["e"] == 10000


def test_a_chain_of_wash_sales_is_refused():
    """The new shares were sold before the old ones: their row is there already."""
    later = sold(price="13000", cost="0", came="05/20/2025", gone="05/28/2025")
    found = given(sold(price="11000"), later, **RSU)
    found.answers |= {"d2.share_source": "rsu", "d2.adjusted_cost": D(12000), "d2.taxed_as_pay": D(12000)}
    assert codes(found) == {"wash_sale_chain_not_covered"}


def test_a_loss_goes_into_the_lot_that_was_sold_later_in_the_year():
    # Loss of 1,000 on 100 shares, 100 others came 14 days before the sale: their cost is 1,000 higher, nobody is asked.
    later = sold(price="13500", cost="0", came="05/20/2025", gone="09/30/2025")
    found = given(sold(price="11000"), later, **RSU)
    found.answers |= {"d2.share_source": "rsu", "d2.adjusted_cost": D(12000), "d2.taxed_as_pay": D(12000)}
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
    assert ("facts_contradict", "replacement_shares", "1g") in contradicted(given(sold(price="11000", b1g="300"), **RSU, replacement_shares=0))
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
    found.answers["s.replacement_shares"] = D(0)
    assert compute_return(found).outcome.amount == 600  # 30% of 3,000 - 1,000
    found.answers |= {"s.replacement_shares": D(50), "s.replacement_in_ira": False}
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
