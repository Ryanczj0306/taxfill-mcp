"""Every ordinary way in which a sale at a loss and new shares meet: how the sold shares were got, how the new ones were, what became
of them, whose they are and what the broker printed. The figures come from the few lines of arithmetic below, share by share, and
never from the program. Each return is also looked at as one that was sent with the broker's figures. All data is invented.

100 shares cost 50 each, pay included, and are sold on June 10 for 40. 40 new ones cost 45 each. Those that are sold bring 50."""
from datetime import date
from decimal import Decimal as D
from itertools import product

import pytest

import hand_cases
from taxfill_core.checkup import CheckupFacts, FilingHistory, TaxPayment, amendment_draft, checkup
from taxfill_core.compute_return import compute_return
from taxfill_core.packet import _ON_SHARE_COST
from test_compute_common import NUMBERS, amounts, facts, w2
from test_compute_employer_stock import came, noted, problems, sold
from test_hand_cases_stock import filed, with_the_cost_on_the_paper

NAME = "Example Corp"
OLD = ("rsu", "restricted_stock", "option", "espp_with_form", "espp", "incentive_option", "own_money")
NEW = ("rsu", "espp_with_form", "own_money")
WHEN = ("kept", "later", "same_day", "before")
DAYS = {"kept": ("06/20/2025", None), "later": ("06/20/2025", "11/03/2025"), "same_day": ("05/20/2025", "06/10/2025"),
        "before": ("05/20/2025", "06/05/2025")}
PAID = {"rsu": 0, "restricted_stock": 1, "option": 30, "espp_with_form": D("42.5"), "espp": D("42.5"), "incentive_option": 30, "own_money": 50}


@pytest.fixture(autouse=True)
def _read_the_law_once(monkeypatch):
    hand_cases.read_the_law_once(monkeypatch)


def form(kind, day, shares, value, price, owner):
    boxes = {"2": day, "4": str(value), "5": str(shares)}
    if kind == "3921":
        return kind, owner, {**boxes, "1": "02/01/2023", "3": str(price), "transferor_name": NAME}
    return kind, owner, {**boxes, "1": "01/02/2025", "3": str(value), "5": str(price), "6": str(shares), "8": str(price), "corporation_name": NAME}


def world(old, new, when, spouse=False, broker_moves=False):
    """(the facts, what stands on Form 1040 line 7a, on Schedule 1 line 8k). ``broker_moves``: the broker saw the wash sale by its own
    cost, shows it in box 1g and has put it into box 1e of the new shares."""
    came_on, gone = DAYS[when]
    papers, said = [("W-2", "taxpayer", {**w2("100000", "15000")[2], "12a": "V 2000.00"})], {}
    seen = 40 * max(0, D(PAID[old]) - 40) if broker_moves else D(0)

    def sale(kind, day, sold_on, shares, cost, price, owner, printed, more):
        papers.append(("1099-B", owner, sold(price=str(price), cost=str(printed), came=day, gone=sold_on, what=f"{shares} sh {NAME}",
                                            b12=True, b5=False, **more)[2]))
        id_, whole = f"d{len(papers) - 1}", D(cost * shares)
        here = {"share_source": "espp" if kind == "espp_with_form" else kind, "adjusted_cost": whole, "share_split": D(1), "plan_under_423": True,
                "section_83b_copy": "no", "share_price_paid": D(PAID[kind]) * shares, "replacement_in_ira": False, "split_in_the_year": False,
                "taxed_as_pay": whole - D(PAID[kind]) * shares if kind in ("rsu", "restricted_stock", "option") else D(0)}
        if kind in ("own_money", "espp_with_form", "incentive_option"):
            del here["adjusted_cost"]
        if kind == "own_money":
            here = {"share_source": "own_money_beside_plan", "replacement_in_ira": False, "split_in_the_year": False}
        said.update({f"{id_}.{q}": a for q, a in here.items()})
        return id_

    if old in ("espp_with_form", "incentive_option"):
        papers.append(form("3922" if old.startswith("espp") else "3921", "01/10/2025", 100, 50, PAID[old], "taxpayer"))
    first = sale(old, "01/10/2025", "06/10/2025", 100, 50, 4000, "taxpayer", D(PAID[old]) * 100, {"b1g": str(seen)} if seen else {})
    owner = "spouse" if spouse else "taxpayer"
    if new == "espp_with_form":
        papers.append(form("3922", came_on, 40, 45, D("38.25"), owner))
    if gone:
        paid = {"rsu": D(0), "espp_with_form": D("38.25") * 40, "own_money": D(1800)}[new]
        second = sale(new, came_on, gone, 40, 45, 2000, owner, paid + seen, {})
        said[f"{second}.replacement_shares"], said[f"{second}.wash_sale_in_cost"] = [], seen if new == "own_money" else D(0)
        if new == "rsu":
            said[f"{second}.taxed_as_pay"] = D(1800)
        if new == "espp_with_form":
            said[f"{second}.taxed_as_pay"] = D(0)
    told = not gone and new != "espp_with_form"
    said[f"{first}.replacement_shares"] = came(d0620=40) if told else []
    found = facts(*papers, sales_adjustments=False, foreign_trust=False, sold_employer_stock=True, incentive_shares_kept=False, **NUMBERS,
                  status="married_filing_jointly" if spouse else "single")
    found.answers |= said

    # By hand. A new share takes over 10 of loss, unless it was gone by the day of the sale.
    replaced = 0 if when == "before" else 40
    if old == "incentive_option":  # pay of 10 a share, the gain; 20, the whole spread, for a share that was replaced: no loss that counts
        loss, pay = 0, 1000 + 10 * replaced
    else:
        loss, pay = 1000 - 10 * replaced, 750 if old.startswith("espp") else 0
    if gone:
        loss += 10 * replaced - 200
        pay += 270 if new == "espp_with_form" else 0  # (45 - 38.25) x 40
    return found, -loss, pay


CELLS = [cell for cell in product(OLD, NEW, WHEN)]


@pytest.mark.parametrize("old,new,when", CELLS)
def test_the_loss_and_the_pay(old, new, when):
    for spouse in (False, True):
        found, gain, pay = world(old, new, when, spouse=spouse)
        done = compute_return(found)
        assert (amounts(done).get("7a", 0), amounts(done, "sched_1").get("8k", 0)) == (gain, pay), spouse
        kept = sum(n.params["amount"] for n in done.notes if n.code == "wash_sale_keep")
        assert kept == (400 if when == "kept" else 0)


@pytest.mark.parametrize("old,new,when", [c for c in CELLS if c[0] in ("espp_with_form", "own_money") and c[2] != "kept"])
def test_the_loss_counts_once_where_the_broker_has_moved_it(old, new, when):
    if when == "before":  # shares that were gone are no question of the cost here: cs56
        return
    found, gain, pay = world(old, new, when, broker_moves=True)
    done = compute_return(found)
    assert (amounts(done).get("7a", 0), amounts(done, "sched_1").get("8k", 0)) == (gain, pay)


def after_december(new, sold_later, taken, day="2024-12-20"):
    """40 shares go on January 10 for 10 less than their cost. 40 came on December 20, ``taken`` of them with a loss of last year in them
    already, and 20 on January 15, which are kept."""
    us = f"{day[5:7]}/{day[8:]}/{day[:4]}"
    papers = [("W-2", "taxpayer", w2("100000", "15000")[2]), ("1099-B", "taxpayer", sold(
        price="1600", came="08/15/2024", gone="01/10/2025", what=f"40 sh {NAME}")[2])]
    said = {"d1.share_source": "rsu", "d1.adjusted_cost": D(2000), "d1.taxed_as_pay": D(2000), "d1.replacement_in_ira": False,
            "d1.split_in_the_year": False, "d1.taken_last_year": [{"day": day, "shares": str(taken)}] if taken else []}
    others = came(d0115=20)
    if new == "espp_with_form":
        papers.append(form("3922", us, 40, 45, D("38.25"), "taxpayer"))
        papers[-1][2]["1"] = "07/01/2024"
    elif not sold_later:
        others = [{"day": day, "shares": "40"}, *others]
    said["d1.replacement_shares"] = others
    if sold_later:
        id_ = f"d{len(papers)}"
        paid = {"rsu": 0, "espp_with_form": 1530, "own_money": 1800}[new]
        papers.append(("1099-B", "taxpayer", sold(price="2000", cost=str(paid), came=us, gone="07/10/2025", what=f"40 sh {NAME}", b12=True, b5=False)[2]))
        said |= {f"{id_}.share_source": {"espp_with_form": "espp", "own_money": "own_money_beside_plan"}.get(new, new), f"{id_}.share_split": D(1),
                 f"{id_}.adjusted_cost": D(1800), f"{id_}.taxed_as_pay": D(1800) if new == "rsu" else D(0), f"{id_}.replacement_shares": [], f"{id_}.wash_sale_in_cost": D(0)}
        if new != "rsu":
            del said[f"{id_}.adjusted_cost"]
    found = facts(*papers, sales_adjustments=False, foreign_trust=False, sold_employer_stock=True, incentive_shares_kept=False, **NUMBERS)
    found.answers |= said
    first = 0 if taken else 40        # the earliest shares, if they are free, then those of January 15
    second = min(40 - first, 20)
    gain = -10 * (40 - first - second) + (200 - 10 * first if sold_later else 0)
    return found, gain, 270 if sold_later and new == "espp_with_form" else 0


@pytest.mark.parametrize("taken", [0, 40])
@pytest.mark.parametrize("sold_later", [False, True])
@pytest.mark.parametrize("new", NEW)
def test_new_shares_that_a_loss_of_last_year_went_into(new, sold_later, taken):
    found, gain, pay = after_december(new, sold_later, taken)
    done = compute_return(found)
    assert (amounts(done).get("7a", 0), amounts(done, "sched_1").get("8k", 0)) == (gain, pay)
    assert ("last_year_loss_not_added" in noted(done)) == bool(sold_later and taken)
    assert noted(done).get("new_shares_taken_last_year") == (
        {"document_id": "d1", "date": "2024-12-20", "shares": "40"} if taken else None)


@pytest.mark.parametrize("new,sold_later", product(NEW, (False, True)))
def test_there_is_no_figure_where_last_year_took_a_part_of_the_new_shares(new, sold_later):
    [stop] = problems(after_december(new, sold_later, 15)[0])
    assert (stop.code, stop.kind) == ("last_year_loss_in_some_new_shares_not_covered", "out_of_scope")
    assert stop.params == {"document_id": "d1", "person": "d1", "date": "2024-12-20", "shares": "15", "came": "40"}


def test_shares_of_the_day_of_the_sold_ones_that_took_a_loss_of_last_year():
    """60 came on December 20 and 40 of them go on January 10. All 60 took a loss, or none did: then the 20 that are kept take 200 of the 400."""
    found = facts(("W-2", "taxpayer", w2("100000", "15000")[2]), ("1099-B", "taxpayer", sold(
        price="1600", came="12/20/2024", gone="01/10/2025", what=f"40 sh {NAME}")[2]), sales_adjustments=False, foreign_trust=False,
        sold_employer_stock=True, **NUMBERS)
    found.answers |= {"d1.share_source": "rsu", "d1.adjusted_cost": D(2000), "d1.taxed_as_pay": D(2000), "d1.replacement_in_ira": False,
                      "d1.split_in_the_year": False, "d1.replacement_shares": [{"day": "2024-12-20", "shares": "20"}]}
    for taken, gain in ((0, -200), (60, -400)):
        found.answers["d1.taken_last_year"] = [{"day": "2024-12-20", "shares": str(taken)}] if taken else []
        assert amounts(compute_return(found))["7a"] == gain
    found.answers["d1.taken_last_year"] = [{"day": "2024-12-20", "shares": "25"}]
    assert [p.code for p in problems(found)] == ["last_year_loss_in_some_new_shares_not_covered"]


# ── shares that hold a loss of last year and are sold ────────────────────────
@pytest.mark.parametrize("price,every,new,gain", [
    # 100 shares cost 20 each, pay included, and 240 of a loss of last year. By hand, as if each had 2.40 of it, or 20 of them 12.
    (22, None, None, -40), (22, True, 20, -32), (22, False, 20, None),
    (23, True, 20, 60), (23, True, None, 60), (23, False, None, 60), (23, False, 20, None)])
def test_a_loss_of_last_year_in_shares_that_are_sold(price, every, new, gain):
    """Where all are sold and none come, the sum is the same whichever took the loss. A gain in all can still hide a loss of 20 of them."""
    paper = form("3922", "12/31/2024", 100, 20, 17, "taxpayer")
    paper[2]["1"] = "07/01/2024"
    found = facts(("W-2", "taxpayer", w2("100000", "15000")[2] | {"3": "99700", "5": "99700"}), paper, ("1099-B", "taxpayer", sold(
        price=str(100 * price), cost="1940", came="12/31/2024", gone="09/10/2025", what=f"100 sh {NAME}", b12=True, b5=False)[2]),
        sales_adjustments=False, foreign_trust=False, sold_employer_stock=True, **NUMBERS)
    found.answers |= {"d2.share_source": "espp", "d2.share_split": D(1), "d2.taxed_as_pay": D(300), "d2.earlier_wash_sale": D(240),
                      "d2.replacement_shares": came(d0920=new) if new else [], "d2.replacement_in_ira": False, "d2.split_in_the_year": False}
    if every is None:
        assert amounts(compute_return(found))["7a"] == gain  # nothing is asked where no new shares came
        return
    [asked] = problems(found) if price > 22 or new else [None]
    assert asked.params["question"] == "last_year_loss_in_every_share"
    found.answers["d2.last_year_loss_in_every_share"] = every
    if gain is None:
        assert [(p.code, p.kind) for p in problems(found)] == [("last_year_loss_in_some_shares", "missing")]
        return
    done = compute_return(found)
    assert amounts(done)["7a"] == gain
    if price == 22:  # the days of the shares sold last year are on no paper here
        assert noted(done)["wash_sale_keep"] == {"document_id": "d2", "amount": 8, "shares": "20", "days": 0}


def part_two(found, sent, only):
    """What the draft of Part II says, without the list of the lines."""
    outcome, sent_on = sent.outcome, date(2026, 4, 10)
    history = FilingHistory(
        filed_on=sent_on, refund_received=outcome.amount if outcome.kind == "refund" else None, irs_changed=False, amended_before=False,
        payments=[TaxPayment(kind="with_return", paid_on=sent_on, amount=outcome.amount)] if outcome.kind == "owed" else [], extended=False,
        abroad=False, disaster=False)
    paper = filed(sent, only=only)
    result = checkup(paper, CheckupFacts(year=2025, facts=found, problems=[]), history=history, today=hand_cases.TODAY)
    if not result.totals.difference:
        return None
    draft = amendment_draft(result, paper, history)
    assert draft.missing == []
    return [text for text in draft.explanation if not text.startswith("1040-X line")]


@pytest.mark.parametrize("only", [None, ["f1040"]])
@pytest.mark.parametrize("old,new,when", CELLS)
def test_a_return_that_was_sent_with_the_figures_of_the_broker_says_why(old, new, when, only):
    """Part II of Form 1040-X has the reasons and never a comparison of two rows of one number, which can be two sales."""
    found, *_ = world(old, new, when)
    done, sent = compute_return(found), with_the_cost_on_the_paper(found)
    told = part_two(found, sent, only)
    if told is None:  # the loss moved into shares of the same return, or the pay that was left out is the cost that was
        assert amounts(done)["9"] == amounts(sent)["9"]
        return
    assert told and all(text.startswith(_ON_SHARE_COST) for text in told), told
    plans = old != "own_money" or when != "kept" and new != "own_money"
    washed = "wash_sales_worked_out" in noted(done)
    assert any("Form 1099-B" in text for text in told) == plans
    assert any(text.startswith("Wash sales (section 1091)") for text in told) == washed == (when != "before")


def test_a_return_with_the_right_cost_and_no_wash_sale_names_that_alone():
    for old in ("rsu", "own_money"):
        found, *_ = world(old, "own_money", "kept")
        sent = compute_return(found.model_copy(update={"wash_sales_left_out": True}))
        assert amounts(sent)["7a"] == -1000
        for only in (None, ["f1040"]):
            assert part_two(found, sent, only) == ["Wash sales (section 1091): losses of $400 on shares are not allowed now, because I got other shares of the same company "
                            "within 30 days before or after the sales. They are in the cost of those other shares. The original return has $0."]


@pytest.mark.parametrize("new,sold_later", product(NEW, (False, True)))
def test_a_sent_return_where_last_year_had_taken_the_new_shares(new, sold_later):
    found, *_ = after_december(new, sold_later, 40)
    told = part_two(found, with_the_cost_on_the_paper(found), None)
    assert all(text.startswith(_ON_SHARE_COST) for text in told)
    assert any("losses of $200 on shares" in text for text in told)  # into the 20 shares of January 15


def test_a_sent_return_calls_no_cost_pay_where_nobody_was_asked():
    """40 shares of January 17, worth 3,200, hold 80 of a loss of last year. Box 14 has the pay of more shares, so nobody asks."""
    for label, whole in (("RSU 12000.00", True), ("RSU 3280.00", False)):
        found = facts(("W-2", "taxpayer", {**w2("100000", "15000")[2], "14a": label}), ("1099-B", "taxpayer", sold(
            price="3000", came="01/17/2025", gone="02/03/2025", what=f"40 sh {NAME}")[2]), sales_adjustments=False, foreign_trust=False,
            sold_employer_stock=True, **NUMBERS)
        found.answers |= {"d1.share_source": "rsu", "d1.adjusted_cost": D(3280), "d1.replacement_shares": []}
        [told] = part_two(found, with_the_cost_on_the_paper(found), None)
        made_of = "" if whole else ", of which $3,280 was taxed as pay"
        assert told == ("I sold shares that I received from my employer. The original return used the cost shown on Form 1099-B, $0. "
                        f"My cost is $3,280{made_of}. The attached statement explains it sale by sale.")
