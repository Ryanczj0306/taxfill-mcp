"""Money after a return was filed: payments, refunds, interest, letters of the IRS, amendments. Every expected figure is worked
by hand beside it, or kept by the plain account at the end of this file. All data is invented."""
import random
from datetime import date, timedelta
from decimal import Decimal

import pytest
import test_compute_common as common
import test_compute_nonresident as abroad
import test_compute_nonresident_income as income
from test_checkup import (
    PLAIN,
    TODAY,
    WRONG_WITHHOLDING,
    _read_the_law_once,  # noqa: F401  (a fixture)
    after_filing,
    as_computed,
    facts,
    filed,
    one_form_left_out,
    run,
    typing_mistake,
    unable,
    w2,
    why,
)

from test_checkup_facts import INDIA, STUDENT_PAY, itemizer, sent_with
from test_compute_shared import korean, student

from taxfill_core import checkup as module
from taxfill_core.checkup import FilingHistory, IrsAdjusted, TaxPayment, amendment_draft
from taxfill_core.compute.models import ComputedReturn, Residency
from taxfill_core.compute.shared import refund_or_owed
from taxfill_core.compute.sheet import Sheet
from taxfill_core.compute_return import compute_return
from taxfill_core.read_return import KEY_LINES

IRS = dict(irs_changed=True, amended_before=False)
OWN = dict(irs_changed=False, amended_before=True)
BOTH = dict(irs_changed=True, amended_before=True)
LATE = {"refund_received": 0, "refund_difference": "not_yet_issued"}
DEBT = "treasury_offset"
BANK = dict(interest_adjustments=False, dividend_adjustments=False, foreign_trust=False)


def with_return(amount):
    return TaxPayment(kind="with_return", amount=amount, paid_on=date(2026, 4, 1))


def after(tax, payments, said=None, **more):
    """The return after a change, and the outcome its paper prints: + overpaid, - owed."""
    outcome = {} if said is None else {"overpaid": said} if said > 0 else {"owed": -said}
    return {"irs_adjusted": IrsAdjusted(total_tax=tax, total_payments=payments, **outcome, **more)}


@pytest.fixture
def money(monkeypatch):
    """A checkup from total tax and total payments alone: the calculator is told what comes out."""
    def go(sent, right, history, *, applied=0, penalty=0, extension=0, claimed=True, today=TODAY):
        s = Sheet(2025)
        for line, amount in zip(("24", "33"), right):
            s.put("f1040", line, amount, "document", "sum_boxes")
        if extension and not claimed:  # it stands in the answers, and not on the filed return
            s.put("sched_3", "10", extension, "answer", "sum_boxes")
        done = ComputedReturn(year=2025, form="1040", filing_status="single", scope_id="test", forms=s.forms,
                              outcome=refund_or_owed(s, "f1040"))
        monkeypatch.setattr(module, "compute_return", lambda f: done)
        tax, payments = sent
        over, owed = max(0, payments - tax), max(0, tax - payments + penalty)
        lines = {"l24": tax, "l33": payments, "l34": over, "l35a": max(0, over - applied - penalty), "l36": applied, "l37": owed,
                 "l38": penalty}
        schedules = {"sched_3": {"10": extension, "15": extension}} if extension and claimed else None
        return run(filed(whole=False, schedules=schedules, **lines), facts(),
                   FilingHistory(**{"payments": [], "filed_on": date(2026, 4, 1), "extended": False, **history}), today)
    return go


def said(hints):
    return [(h.code, *h.params.values()) for h in hints]


def held(result):
    t = result.totals
    return t.difference, t.still_open, t.direction


# ── what is open, by hand ────────────────────────────────────────────────────
@pytest.mark.parametrize("sent, right, history, expected, notes", [
    # The IRS added 517 of tax after a refund of 1,417. The bill had 24 of interest in it, and was paid. Until somebody says
    # so, the 24 are no refund that is open.
    ((19883, 21300), (20400, 21300), dict(IRS, refund_received=1417, payments=[after_filing(541)], **after(20400, 21300, -541)),
     (0, None, None), [("bill_includes_refund", 1417), ("already_changed_by_irs",), ("payment_may_hold_interest", 24)]),
    ((19883, 21300), (20400, 21300), dict(IRS, refund_received=1417, payments=[after_filing(541, interest=24)],
                                          **after(20400, 21300, -541)),
     (0, 0, None), [("bill_includes_refund", 1417), ("already_changed_by_irs",)]),
    # 6,240 of tax, 1,248 of penalty and 210 of interest: 7,698.
    ((19883, 21300), (26123, 21300), dict(IRS, refund_received=1417, payments=[after_filing(7698)], **after(26123, 21300, -7698)),
     (0, None, None), [("bill_includes_refund", 1417), ("already_changed_by_irs",), ("payment_may_hold_interest", 1458)]),
    ((19883, 21300), (26123, 21300), dict(IRS, refund_received=1417, payments=[after_filing(7698, interest=1458)],
                                          **after(26123, 21300, -7698)),
     (0, 0, None), [("bill_includes_refund", 1417), ("already_changed_by_irs",)]),
    # The 765 of the return were paid in August with 26 of interest.
    ((10815, 10050), (10815, 10050), dict(PLAIN, payments=[after_filing(791)]), (0, None, None), [("payment_may_hold_interest", 26)]),
    ((10815, 10050), (10815, 10050), dict(PLAIN, payments=[after_filing(791, interest=26)]), (0, 0, None), []),
    # All of the payment is said to be tax: then the 26 are a refund.
    ((10815, 10050), (10815, 10050), dict(PLAIN, payments=[after_filing(791, interest=0)]), (0, 26, None), []),
    # Later the IRS added 500, not paid yet: 1,265 - 791 = 474 at least, and more if part of the 791 was interest.
    ((10815, 10050), (11315, 10050), dict(IRS, payments=[after_filing(791)], **after(11315, 10050)),
     (0, -474, None), [("already_changed_by_irs",), ("interest_not_answered", 791)]),
    # The 765 were paid in August, and a bill for 26 of interest after that. Both came to 791, and the 26 are no tax.
    ((10815, 10050), (11315, 10050), dict(IRS, payments=[after_filing(765), after_filing(26)], **after(11315, 10050)),
     (0, -474, None), [("already_changed_by_irs",), ("interest_not_answered", 26)]),
    ((10815, 10050), (11315, 10050), dict(IRS, payments=[after_filing(765, interest=0), after_filing(26, interest=26)],
                                          **after(11315, 10050)), (0, -500, None), [("already_changed_by_irs",)]),
    # A letter that is not paid: 9,297 - 8,760 + 571 = 1,108.
    ((7779, 8350), (9297, 8760), dict(IRS, refund_received=571, **after(9297, 8760, -1108)),
     (0, -1108, None), [("bill_includes_refund", 571), ("already_changed_by_irs",)]),
    # Paid in parts, 350 of 528: a part goes to the tax first, so nothing has to be asked about interest.
    ((6624, 6000), (7152, 6000), dict(IRS, payments=[with_return(624), after_filing(200), after_filing(150)], **after(7152, 6000, -528)),
     (0, -178, None), [("bill_includes_payments", 624), ("already_changed_by_irs",)]),
    # An own Form 1040-X for 1,000 of withholding: the refund came, or is on its way.
    ((7427, 7240), (7427, 8240), dict(OWN, refund_received=1000, payments=[with_return(187)], **after(7427, 8240, 1000)),
     (0, 0, None), [("bill_includes_payments", 187), ("already_amended",)]),
    ((7427, 7240), (7427, 8240), dict(OWN, **LATE, payments=[with_return(187)], **after(7427, 8240, 1000)),
     (0, 1000, None), [("refund_not_arrived", 1000), ("bill_includes_payments", 187), ("already_amended",)]),
    # An own Form 1040-X with 726 to pay, after a refund of 949.
    ((12751, 13700), (13477, 13700), dict(OWN, refund_received=949, payments=[after_filing(726)], **after(13477, 13700, -726)),
     (0, 0, None), [("bill_includes_refund", 949), ("already_amended",)]),
    # The refund has not come, and by the new figures it is 132 less.
    ((8945, 11480), (9077, 11480), dict(PLAIN, **LATE), (-132, 2403, "pay"), [("refund_not_arrived", 2535)]),
    # All of the refund went to another debt. 1,000 more was due, and came after an own Form 1040-X.
    ((9295, 10000), (8295, 10000), dict(PLAIN, refund_received=0, refund_difference=DEBT), (1000, 1000, "claim"), []),
    ((9295, 10000), (8295, 10000), dict(OWN, refund_received=705, refund_difference=DEBT, **after(8295, 10000)),
     (0, 0, None), [("already_amended",)]),
    # The return is as it should be, and its 765 were never paid.
    ((10815, 10050), (10815, 10050), PLAIN, (0, -765, None), []),
    # Never paid either, and the correction is in the person's favour: 947 owed on the return, 547 by the W-2. Nothing can be
    # claimed back.
    ((10947, 10000), (10947, 10400), PLAIN, (400, -547, None), []),
    # Two changes: an own one with 418 to pay, then a letter with 684. 17,100 + 418 + 684 - 1,755 = 16,447.
    ((14445, 16200), (16447, 17100), dict(BOTH, refund_received=1755, payments=[after_filing(418), after_filing(684)],
                                          **after(16447, 17100, -684)),
     (0, 0, None), [("bill_includes_refund", 1755), ("already_changed_by_irs",)]),
    # The IRS was wrong by 198, and they were paid.
    ((13026, 14600), (13026, 14600), dict(IRS, refund_received=1574, payments=[after_filing(198)], **after(13224, 14600, -198)),
     (198, 198, "claim"), [("bill_includes_refund", 1574)]),
    # The IRS took 1,000 of withholding away.
    ((13235, 13000), (13235, 12000), dict(IRS, payments=[with_return(235), after_filing(1000)], **after(13235, 12000, -1000)),
     (0, 0, None), [("bill_includes_payments", 235), ("already_changed_by_irs",)]),
    # An own Form 1040-X that went too far: line 21 was 539, and the first refund 160. 435 are right, so 264 go back.
    ((10320, 10480), (10045, 10480), dict(OWN, refund_received=699, **after(9781, 10480, 539)),
     (-264, -264, "pay"), [("bill_includes_refund", 160)]),
    # A letter asks for the tax with the interest of 40 until today.
    ((7779, 8350), (9297, 8760), dict(IRS, refund_received=571, **after(9297, 8760, -1148)),
     (0, -1108, None), [("bill_includes_interest", 40), ("already_changed_by_irs",)]),
    # A figure that nothing explains.
    ((7779, 8350), (9297, 8760), dict(IRS, refund_received=571, **after(9297, 8760, -900)),
     (0, -1108, None), [("bill_not_explained",), ("already_changed_by_irs",)]),
])
def test_what_is_open(money, sent, right, history, expected, notes):
    result = money(sent, right, history)
    assert (held(result), said(result.totals.notes)) == (expected, notes)
    # A day for paying is named while tax is open, and only then.
    unpaid = expected[0] if expected[1] is None else expected[1]
    assert ("interest_from" in {d.code for d in result.deadlines}) is (unpaid < 0)
    # Nothing to claim, no last day for a claim. What is on its way comes without one.
    on_its_way = sum(n[1] for n in notes if n[0] == "refund_not_arrived")
    assert ("refund_claim" in {d.code for d in result.deadlines}) is (unpaid > on_its_way)


def test_before_the_due_date_nothing_is_late(money):
    result = money((10815, 10050), (10815, 10050), dict(PLAIN, filed_on=date(2026, 3, 1)), today=date(2026, 4, 1))
    assert [(d.code, d.date, d.passed) for d in result.deadlines] == [
        ("filed_on_time", date(2026, 4, 15), False), ("interest_from", date(2026, 4, 15), False)]


@pytest.mark.parametrize("typed, said_paper, expected, notes", [
    # 16,000 withheld and 3,000 paid with Form 4868. An own Form 1040-X raised the tax by 492: line 16 of that form has the
    # 3,000, so whoever copies lines 12 to 15 types 16,000.
    (16000, -492, (0, 0, None), [("extension_payment_added", 3000), ("bill_includes_refund", 1013), ("already_amended",)]),
    (16000, None, (0, 0, None), [("extension_payment_added", 3000), ("already_amended",)]),
    (19000, -492, (0, 0, None), [("bill_includes_refund", 1013), ("already_amended",)]),
    # Another amount is missing: nothing is added.
    (16500, None, (2500, 0, None), []),
    # The paper asks for the 3,000 as well: somebody did not count them. 18,479 - 16,000 + 1,013 = 3,492.
    (16000, -3492, (3000, 0, None), [("bill_includes_refund", 1013)]),
])
def test_the_payment_made_with_an_extension(money, typed, said_paper, expected, notes):
    history = dict(OWN, refund_received=1013, payments=[after_filing(492)], **after(18479, typed, said_paper))
    result = money((17987, 19000), (18479, 19000), history, extension=3000)
    assert (held(result), said(result.totals.notes)) == (expected, notes)


@pytest.mark.parametrize("typed, said_paper, right, expected, notes", [
    # A letter brings a forgotten Form W-2: tax 5,195 -> 13,345, withheld 7,300 -> 11,400. With the 500 of Form 4868 the first
    # refund was 2,605, and the bill is 13,345 - 11,900 + 2,605 = 4,050. The letter lists the two Forms W-2.
    (11400, None, (13345, 11900), (0, -4050, None), [("extension_payment_added", 500), ("already_changed_by_irs",)]),
    (11400, -4050, (13345, 11900), (0, -4050, None), [
        ("extension_payment_added", 500), ("bill_includes_refund", 2605), ("already_changed_by_irs",)]),
    # By the Forms W-2, 100 more was withheld than the letter has. Only its bill shows that the 500 are missing.
    (11400, -4050, (13345, 12000), (100, -3950, None), [("extension_payment_added", 500), ("bill_includes_refund", 2605)]),
    # 4,350 would be those 4,050 and 300 of interest, and 200 less than without the 500. That is a guess, so nothing is added.
    (11400, -4350, (13345, 12000), (600, -3950, None), [("bill_not_explained",)]),
    # The letter took the 500 back: 5,195 - 7,300 + 2,605 = 500, and 20 of interest. That fits, and 520 of interest would not.
    (7300, -520, (5195, 7800), (500, 0, None), [("bill_includes_interest", 20)]),
    # By the person's own answer nothing was paid with an extension, and the letter took the 500 off the return.
    (7300, None, (5195, 7300), (0, -500, None), [("already_changed_by_irs",)]),
    # A letter that still counts them does not agree with that answer.
    (7300, 2605, (5195, 7300), (-500, -500, "pay"), [("extension_payment_added", 500)]),
    # The typed total is the one of the documents. That a bill of 3,550 would fit 500 more is chance: 500 were paid before it
    # came, say. With them the total would fit nothing.
    (11900, -3550, (13345, 11900), (0, -4050, None), [("bill_not_explained",), ("already_changed_by_irs",)]),
])
def test_that_payment_after_a_change_of_what_was_withheld(money, typed, said_paper, right, expected, notes):
    tax = 5195 if right[0] == 5195 else 13345
    result = money((5195, 7800), right, dict(IRS, refund_received=2605, **after(tax, typed, said_paper)), extension=500)
    assert (held(result), said(result.totals.notes)) == (expected, notes)


@pytest.mark.parametrize("tax, said_paper, received, paid, expected, notes", [
    # The 500 were never claimed: 7,300 on the return, 7,300 in the letter that raised the tax by 500. They are still to come.
    (5695, None, 2105, 500, (500, 500, "claim"), []),
    (5695, -500, 2105, 500, (500, 500, "claim"), [("bill_includes_refund", 2105)]),
    # Here the letter found them, and sent 7,800 - 5,495 - 2,105 = 200 more.
    (5495, 200, 2305, 0, (0, 0, None), [
        ("extension_payment_added", 500), ("bill_includes_refund", 2105), ("already_changed_by_irs",)]),
])
def test_that_payment_was_not_on_the_return(money, tax, said_paper, received, paid, expected, notes):
    history = dict(IRS, refund_received=received, payments=[after_filing(paid)] if paid else [], **after(tax, 7300, said_paper))
    result = money((5195, 7300), (tax, 7800), history, extension=500, claimed=False)
    assert (held(result), said(result.totals.notes)) == (expected, notes)


FORM_4868 = date(2026, 4, 14)


def before(amount, kind="with_return", interest=0, paid_on=FORM_4868):
    return TaxPayment(kind=kind, amount=amount, paid_on=paid_on, interest=interest)


@pytest.mark.parametrize("sent, right, claimed, amount, more, expected", [
    # 17,409 of tax, 16,500 withheld and 1,200 sent with Form 4868: 291 came back in October, and nothing is open.
    ((17409, 17700), (17409, 17700), True, 1200, dict(refund_received=291), (0, 0, None)),
    # 16,000 withheld: 209 were left, and went with the return.
    ((17409, 17200), (17409, 17200), True, 1200, dict(payments=[before(209, paid_on=date(2026, 9, 28))]), (0, 0, None)),
    # The return forgot the 909 and asks for them. They were paid once, so they do not come back.
    ((17409, 16500), (17409, 17409), False, 909, {}, (909, 0, None)),
])
@pytest.mark.parametrize("kind", ["with_return", "after_filing"])
@pytest.mark.parametrize("interest", [0, None])
@pytest.mark.parametrize("parts", [1, 2])
def test_the_payment_with_the_extension_is_counted_once(money, sent, right, claimed, amount, more, expected, kind, interest, parts):
    """However somebody enters it once more: by either kind, with the question about interest open, in two parts."""
    others = more.get("payments", [])
    again = [before(n, kind, interest) for n in ([amount] if parts == 1 else [amount - 300, 300])]
    history = dict(PLAIN, **{**more, "payments": again + others}, filed_on=date(2026, 9, 28), extended=True)
    result = money(sent, right, history, extension=amount, claimed=claimed)
    once = money(sent, right, {**history, "payments": others}, extension=amount, claimed=claimed)
    assert held(result) == held(once) == expected
    assert said(result.totals.notes) == [("extension_payment_counted_once", amount)] and once.totals.notes == []
    assert result.totals.connection == once.totals.connection and result.totals.paid == sum(p.amount for p in others)


@pytest.mark.parametrize("payment", [
    before(909, paid_on=date(2026, 9, 10)),     # with the return itself, months after Form 4868: paid twice
    before(909, "after_filing", 9, date(2026, 5, 2)),   # with interest: no payment with Form 4868 has any
    before(400),                                # another amount
])
def test_another_payment_is_no_payment_with_the_extension(money, payment):
    history = dict(PLAIN, payments=[payment], filed_on=date(2026, 9, 10), extended=True)
    result = money((17409, 16500), (17409, 17409), history, extension=909, claimed=False)
    assert held(result) == (909, payment.tax, "claim") and result.totals.notes == []


def test_interest_in_a_letter_does_not_hide_that_payment(money):
    # 4,000 more tax after a refund of 1,013, and a penalty of 20%: 4,800. Without the 300 paid with Form 4868, 4,300 would be
    # owed and 500 the penalty: less of it, and still wrong.
    history = dict(IRS, refund_received=1013, **after(21987, 18700, -4800))
    result = money((17987, 19000), (21987, 19000), history, extension=300)
    assert (held(result), said(result.totals.notes)) == ((0, -4000, None), [
        ("extension_payment_added", 300), ("bill_includes_interest", 800), ("already_changed_by_irs",)])
    # 400 came and the rest went to a debt: of 1,013 as filed, or of 521 as changed? That is no sign that the 3,000 were
    # taken back, only that nobody can say what was sent.
    history = dict(IRS, refund_received=400, refund_difference=DEBT, **after(18479, 16000))
    result = money((17987, 19000), (18479, 19000), history, extension=3000)
    assert (held(result), said(result.totals.notes)) == ((0, None, None), [("extension_payment_added", 3000), ("already_changed_by_irs",)])
    assert "refund_offset_unclear" in unable(result)


def test_lines_36_and_38_belong_to_the_balance(money):
    # 2,245 over, 1,500 of it kept for 2026, so 745 came. 110 more of tax: 110 go back.
    kept = dict(PLAIN, refund_received=745)
    assert held(money((15655, 17900), (15765, 17900), kept, applied=1500)) == (-110, -110, "pay")
    assert held(money((15655, 17900), (15655, 17900), kept, applied=1500)) == (0, 0, None)
    # A penalty of 118 is in line 37: 16,095 - 13,195 + 118 = 3,018, paid with the return. Nobody has to name it.
    assert held(money((16095, 13195), (16095, 13195), dict(PLAIN, payments=[with_return(3018)]), penalty=118)) == (0, 0, None)
    # Paid later, with 40 of interest. Whoever is asked for interest and penalties says 158, or leaves out what the return shows.
    for named in (158, 40):
        late = dict(PLAIN, payments=[after_filing(3058, interest=named)])
        assert held(money((16095, 13195), (16095, 13195), late, penalty=118)) == (0, 0, None), named
    totals = money((16095, 13195), (16095, 13195), late, penalty=118).totals
    assert (totals.paid, totals.interest) == (3058, 40)


def test_a_refund_that_needs_a_reason(money):
    # 1,305 on the return, 1,200 came.
    result = money((8695, 10000), (8695, 10000), dict(PLAIN, refund_received=1200))
    assert held(result) == (0, None, None) and "refund_difference_unexplained" in unable(result)
    # Two changes, and part of a refund went to a debt: the paper bears out which. 500 went there, 1,255 came.
    history = dict(BOTH, refund_received=1255, refund_difference=DEBT, payments=[after_filing(418), after_filing(684)])
    clear = money((14445, 16200), (16447, 17100), {**history, **after(16447, 17100, -684)})
    assert held(clear) == (0, 0, None) and clear.totals.refund_offset == 500
    unclear = money((14445, 16200), (16447, 17100), {**history, **after(16447, 17100)})
    assert held(unclear) == (0, None, None) and "refund_offset_unclear" in unable(unclear)
    # An own Form 1040-X brought 500 more, then a letter took 110 back: 1,524 + 500 came, and the bill shows that both count.
    history = dict(BOTH, refund_received=2024, **after(14956, 16870, -110))
    assert held(money((14846, 16370), (14956, 16870), history)) == (0, -110, None)


# ── how the amounts hang together ────────────────────────────────────────────
@pytest.mark.parametrize("sent, right, history, expected", [
    # 1,100 came, 172 are right: 928 go back.
    ((8000, 9100), (8928, 9100), dict(refund_received=1100), [("received", 1100), ("refund_less", 172, 928)]),
    ((8000, 9100), (9500, 9100), dict(refund_received=1100), [("received", 1100), ("owed_more", 400, 1500)]),
    ((8000, 9100), (7500, 9100), dict(refund_received=1100), [("received", 1100), ("refund_more", 1600, 500)]),
    # 460 were paid, and there is a refund of 1,925 instead: 2,385.
    ((7460, 7000), (5075, 7000), dict(payments=[with_return(460)]), [("paid", 460), ("refund_more", 1925, 2385)]),
    # 3,967 were paid, and 2,485 are owed: 1,482 come back.
    ((37067, 33100), (37067, 34582), dict(payments=[with_return(3967)]), [("paid", 3967), ("owed_less", 2485, 1482)]),
    ((9000, 8000), (9600, 8000), dict(payments=[with_return(1000)]), [("paid", 1000), ("owed_more", 1600, 600)]),
    # The refund on the way comes whole. After that 132 go back.
    ((8945, 11480), (9077, 11480), LATE, [("on_its_way", 2535), ("refund_less", 2403, 132)]),
    ((9295, 10000), (8295, 10000), dict(refund_received=400, refund_difference=DEBT),
     [("received", 400), ("used_for_debt", 305), ("refund_more", 1705, 1000)]),
    # 600 of 1,000 were paid, and 600 are right.
    ((9000, 8000), (8600, 8000), dict(payments=[with_return(600)]), [("paid", 600), ("nothing_moves",)]),
    # Nothing went either way yet.
    ((10947, 10000), (10947, 10400), {}, [("lowers_what_is_owed", 947, 547)]),
    ((10947, 10000), (11047, 10000), {}, [("raises_what_is_owed", 947, 1047)]),
    ((9000, 8000), (7600, 8000), {}, [("new_refund", 400)]),
])
def test_the_amounts_are_connected(money, sent, right, history, expected):
    assert said(money(sent, right, dict(PLAIN, **history)).totals.connection) == expected


def test_a_letter_that_is_wrong_still_asks(money):
    """The IRS put the tax up from 11,255 to 11,695 after a refund of 645, and nobody has paid the 440."""
    letter = dict(IRS, refund_received=645, **after(11695, 11900, -440))
    result = money((11255, 11900), (11255, 11900), letter)
    assert held(result) == (440, 0, None)
    assert said(result.totals.connection) == [("received", 645), ("irs_bill_not_owed", 440, 440)]
    # 100 of the 440 are right, or the return was 60 too high as well.
    assert said(money((11255, 11900), (11355, 11900), letter).totals.connection) == [
        ("received", 645), ("refund_less", 545, 100), ("irs_bill_not_owed", 440, 340)]
    assert said(money((11255, 11900), (11195, 11900), letter).totals.connection) == [
        ("received", 645), ("refund_more", 705, 60), ("irs_bill_not_owed", 440, 440)]
    # Paid, with 11.87 of interest: the letter asks for nothing any more, and the 440 come back.
    paid = money((11255, 11900), (11255, 11900), {**letter, "payments": [after_filing(452, interest=12)]})
    assert held(paid) == (440, 440, "claim") and said(paid.totals.connection)[-1] == ("refund_more", 645, 440)
    # The person's own Form 1040-X is no letter.
    own = money((11255, 11900), (11255, 11900), {**letter, "irs_changed": False, "amended_before": True})
    assert said(own.totals.connection) == [("received", 645), ("nothing_moves",)]


def test_money_that_the_irs_sent_by_itself(money):
    """IRC 6404(e)(2): no interest before the IRS asks for it back, up to 50,000 and unless the person caused it."""
    # 825 on the return, and 900 more of withholding in the change: 1,725 came. The return was right.
    sent = dict(IRS, refund_received=1725, **after(8175, 9900, 1725))
    result = money((8175, 9000), (8175, 9000), sent)
    assert held(result) == (-900, -900, "pay") and ("irs_sent_too_much", 900) in said(result.totals.notes)
    assert "interest_from" not in {d.code for d in result.deadlines}
    # The return was 200 too low as well: interest runs on those.
    both = money((8175, 9000), (8375, 9000), sent)
    assert held(both) == (-1100, -1100, "pay") and ("irs_sent_too_much", 900) in said(both.totals.notes)
    assert "interest_from" in {d.code for d in both.deadlines}
    # What the return itself asked for, or an own Form 1040-X, is the person's doing. So is nothing above the limit.
    own = {**sent, "irs_changed": False, "amended_before": True}
    more = {**sent, "refund_received": 50826, **after(8175, 59001, 50826)}
    for wrong, history in (((7000, 9000), dict(PLAIN, refund_received=2000)), ((8175, 9000), own), ((8175, 9000), more)):
        found = money(wrong, (8175, 9000), history)
        assert "irs_sent_too_much" not in {n.code for n in found.totals.notes} and "interest_from" in {d.code for d in found.deadlines}


def test_no_question_about_a_refund_that_would_only_be_interest(money):
    """1,035 with the return, 339 after a letter that added 330 of tax. Of the 339, 9 can only be interest."""
    letter = dict(IRS, payments=[with_return(1035), after_filing(339)], **after(10265, 8900, -339))
    result = money((9935, 8900), (10265, 9400), letter)
    assert held(result) == (500, None, "claim") and "refund_received_unknown" not in unable(result)
    assert ("payment_may_hold_interest", 9) in said(result.totals.notes)
    # Once the 9 are named, 500 are open. With a refund in the change itself the question stays.
    named = money((9935, 8900), (10265, 9400), {**letter, "payments": [with_return(1035), after_filing(339, interest=9)]})
    assert held(named) == (500, 500, "claim")
    refund = money((9935, 8900), (10265, 9400), {**letter, **after(8800, 8900)})
    assert "refund_received_unknown" in unable(refund)


def test_no_connection_without_a_difference_or_a_balance(money):
    assert money((8000, 9100), (8000, 9100), dict(PLAIN, refund_received=1100)).totals.connection == []
    assert money((8000, 9100), (8928, 9100), PLAIN).totals.connection == []


# ── the draft ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("on_return, said_here", [(0, 909), (909, 0), (1200, 909)])
def test_no_draft_when_the_payment_with_the_extension_differs(on_return, said_here):
    """118,000 - 15,750 = 102,250 of income: 5,578.50 + 22% x 53,775 = 17,409. 16,500 were withheld, and 909 sent with Form
    4868. Line 16 of Form 1040-X takes that payment, and only the IRS knows whether it has counted it already."""
    def person(paid):
        return facts(w2(b1="118000.00", b2="16500.00"), **(dict(extension="paid", extension_paid=Decimal(paid)) if paid else {}))
    given, wrong = person(said_here), filed(**as_computed(person(on_return)), schedules={
        "sched_3": {"10": on_return, "15": on_return}} if on_return else None)
    history = FilingHistory(**PLAIN, filed_on=date(2026, 9, 10), extended=True, payments=[], refund_received=0,
                            refund_difference="not_yet_issued")
    draft = amendment_draft(run(wrong, given, history), wrong, history)
    assert draft.result is None and [(u.code, u.params) for u in draft.missing] == [
        ("extension_payment_differs", {"on_return": on_return, "expected": said_here})]


def test_a_change_that_is_the_mistake_itself():
    # 97,200 of wages with 14,600, interest of 880: 98,080 - 15,750 = 82,330; row 82,300-82,350 at 82,325: 5,578.50 + 22% x
    # 33,850 = 13,025.50 -> 13,026. The return says so. The IRS counted the interest twice: 83,210, at 83,225: 13,223.50 ->
    # 13,224, and the 198 were paid.
    given = facts(w2(b1="97200.00", b2="14600.00"), w2("i", "Example Bank", "1099-INT", b1="880.00"), **BANK)
    right = filed(**as_computed(given))
    history = dict(IRS, filed_on=date(2026, 4, 10), refund_received=1574, payments=[after_filing(198, date(2027, 8, 3), 0)])
    asked = FilingHistory(**history, **after(13224, 14600, -198))
    result = run(right, given, asked, date(2028, 1, 10))
    assert result.line_diffs == [] and held(result) == (198, 198, "claim")
    # The return as it was sent has no mistake, but what it was changed to has: the changed lines are asked for.
    draft = amendment_draft(result, right, asked)
    assert [u.code for u in draft.missing] == ["adjusted_columns_missing"]
    columns = {**dict.fromkeys(("4a", "4b", "7", "10", "13", "14", "15"), 0), "1": 98960, "2": 15750, "6": 13224, "12": 14600}
    whole = FilingHistory(**history, **after(13224, 14600, -198, columns=columns))
    draft = amendment_draft(run(right, given, whole, date(2028, 1, 10)), right, whole)
    lines = draft.result.lines
    assert (lines["1.original"], lines["1"], lines["6.original"], lines["6"]) == (98960, 98080, 13224, 13026)
    assert (draft.result.original_overpayment, draft.result.refund, draft.further) == (1574, 198, True)
    assert draft.explanation[0] == "Column A shows the return as it was changed after it was filed."
    # Two years from the payment, when the three years from filing are over.
    late = run(right, given, whole, date(2029, 6, 1))
    assert (late.totals.direction, late.totals.notes[1:]) == ("claim", [])
    assert [(d.code, d.date, d.passed) for d in late.deadlines if d.code != "filed_on_time"] == [
        ("refund_claim", date(2029, 4, 17), True), ("refund_claim_payment", date(2029, 8, 3), False)]


def test_nothing_is_asked_for_when_nothing_is_to_correct():
    given = facts()
    same = filed(whole=False, **{f"l{n}": a for n, a in (("1a", 68000), ("24", 6415), ("33", 6800), ("34", 385))})
    history = FilingHistory(**PLAIN, refund_received=385)
    assert [u.code for u in amendment_draft(run(same, given, history), same, history).missing] == ["nothing_to_correct"]
    # Whether the return was changed since is not known: then nobody can say that.
    unknown = amendment_draft(run(same, given), same).missing
    assert {u.code for u in unknown} == {"amended_before_unknown", "irs_change_unknown", "refund_received_unknown", "line_not_given"}


def test_the_filing_status_leads_the_explanation(monkeypatch):
    # Married on December 31 and filed as single, with the same tax: not one line changes.
    given, done = facts(), compute_return(facts())
    monkeypatch.setattr(module, "compute_return", lambda f: done.model_copy(update={"filing_status": "married_filing_separately"}))
    wrong, history = filed(**as_computed(given)), FilingHistory(**PLAIN, refund_received=385)
    draft = amendment_draft(run(wrong, given, history), wrong, history)
    assert (draft.filed_status, draft.expected_status, draft.missing) == ("single", "married_filing_separately", [])
    assert draft.explanation == ["I am changing my filing status from Single to Married filing separately, because I am considered "
                                 "married for all of 2025."]
    assert (draft.result.bottom_line, draft.result.explanation_points) == (0, [])


@pytest.mark.parametrize("was, is_, why_", [
    ("married_filing_separately", "single", "I was not married on December 31, 2025."),
    ("head_of_household", "single", "I do not meet the rules for head of household."),
    ("single", "head_of_household", "I meet the rules for head of household."),
    ("head_of_household", "married_filing_separately", "I am considered married for all of 2025."),
    ("married_filing_separately", "married_filing_jointly", "my spouse and I choose to file a joint return."),
])
def test_why_the_filing_status_changes(was, is_, why_):
    assert module._status_reason(was, is_, 2025).endswith(f"because {why_}")


def bank(id_, amount):
    return w2(id_, f"Bank {id_}", "1099-INT", b1=amount)


def test_the_explanation_begins_with_the_cause():
    def first(wrong, given, refund, **more):
        history = FilingHistory(**PLAIN, refund_received=refund, **more)
        draft = amendment_draft(run(wrong, given, history), wrong, history)
        assert draft.missing == [] and draft.explanation[-len(draft.result.explanation_points):] == draft.result.explanation_points
        return draft.explanation[:-len(draft.result.explanation_points)], draft.further

    wrong, given = one_form_left_out()
    assert first(wrong, given, 2105) == ([
        "Wages of $38,500 and federal income tax withheld of $4,100 from a Form W-2 were left off the original return."], True)
    wrong, given = typing_mistake()
    assert first(wrong, given, 1109) == (["Federal income tax withheld: $12,870 on the original return. My Form W-2 shows $12,780."], True)
    plain = filed(**as_computed(facts()))
    two = facts(w2(b1="68000.00", b2="6800.00"), bank("a", "410.00"), bank("b", "300.00"), **BANK)
    assert first(plain, two, 385)[0] == ["Taxable interest of $710 from Forms 1099-INT was left off the original return."]
    # A second job without any tax withheld, and dividends: more than one, also as the only amount.
    second = facts(w2(b1="68000.00", b2="6800.00"), w2("d2", "Second Employer", b1="5000.00", b2="0.00"))
    assert first(plain, second, 385)[0] == ["Wages of $5,000 from a Form W-2 were left off the original return."]
    # Not from a paper: the line and both amounts. 17,000 instead of 15,750: 51,000, at 51,025: 6,139.50 -> 6,140.
    deduction = filed(**as_computed(facts(), l12e=17000, l14=17000, l15=51000, l16=6140, l18=6140, l22=6140, l24=6140, l34=660, l35a=660))
    assert first(deduction, facts(), 660)[0] == [
        "Standard deduction or itemized deductions (line 12e): $17,000 on the original return. It should be $15,750."]
    # 215 were paid and no refund ever came: the 600 are a refund, not a further one.
    assert first(filed(**as_computed(facts(), **WRONG_WITHHOLDING)), facts(), None, payments=[with_return(215)])[1] is False


def why_in_words(sent, given):
    return module._reasons(run(sent, given), "single", "single", False)


def test_the_paper_behind_a_schedule_that_was_left_out():
    """Interest above 1,500 comes from Schedule B, and the cause is still the paper."""
    pay = common.w2("88000", "10050")
    for amounts, told in ((("1700",), "$1,700 from a Form 1099-INT"), (("800", "1250"), "$2,050 from Forms 1099-INT")):
        given = common.facts(pay, *(common.form("1099-INT", b1=a) for a in amounts), **BANK)
        assert why_in_words(sent_with(given, "sched_b", f1040={"2b": 0}), given) == [
            f"Taxable interest of {told} was left off the original return."]
    loan = common.form("1098-E", b1="1900")
    given = common.facts(common.w2("60000", "6000"), loan)
    assert why_in_words(sent_with(given, "sched_1", f1040={"10": 0}), given) == [
        "The student loan interest deduction of $1,900 was left off the original return."]
    # With a penalty of 100 for taking out savings early it is not the loan alone, so the line speaks for itself.
    given = common.facts(common.w2("60000", "6000"), loan, common.form("1099-INT", b1="400", b2="100"), **BANK)
    assert why_in_words(sent_with(given, "sched_1", f1040={"10": 0}), given) == [
        "Adjustments to income from Schedule 1, line 26 (line 10): $0 on the original return. It should be $2,000."]
    # 0.9% of 60,000 over 200,000 is 540, and 3.8% of the 20,000 of interest is 760.
    given = common.facts(common.w2("260000", "50000", b5="260000", b6="4310"), common.form("1099-INT", b1="20000"), **BANK)
    assert why_in_words(sent_with(given, "sched_2", "f8959", "f8960", f1040={"23": 0}), given) == [
        "Net investment income tax of $760 was left off the original return.",
        "Additional Medicare Tax of $540 was left off the original return."]


def test_causes_that_the_amounts_alone_would_not_show():
    # 89,000 + 1,400 - 15,750 = 74,650, at 74,675: 5,578.50 + 22% x 26,200 = 11,342.50 -> 11,343. With 1,100 at 15% it is less.
    given = common.facts(common.w2("89000", "12500"), common.form("1099-DIV", b1a="1400", b1b="1100"), **BANK)
    assert why_in_words(sent_with(given, f1040={"16": 11343}), given) == [
        "The original return did not use the lower tax rates for qualified dividends."]
    # 40,000 - 30% x (580,000 - 500,000) = 16,000.
    given = itemizer("580000", "48000")
    for on_5e, told in ((10000, "is $16,000, not $10,000 as on the original return."), (40000, "is $16,000.")):
        more = {"sched_a": {"5e": on_5e, "7": on_5e, "17": on_5e + 17000}, "f1040": {"12e": on_5e + 17000}}
        assert why_in_words(sent_with(given, **more), given) == [f"The limit for state and local taxes {told}"]
    home = dict(itemizable_items="yes", mortgage_fully_deductible=True, itemized_amounts={"mortgage_interest": 9000})
    given = common.facts(common.w2("95000", "12300", b17="12000"), **home)      # 12,000 + 9,000
    assert why_in_words(sent_with(given, "sched_a", f1040={"12e": 15750}), given) == [
        "My itemized deductions of $21,000 are larger than the standard deduction of $15,750 on the original return."]
    # Said once, though it stands on more than one line. The state tax on that pay is a line of its own and comes after it.
    given = abroad.facts("China", STUDENT_PAY)
    claimed, declined = (answered(given, "treaty_exemption", a) for a in ("claim", "do_not_claim"))
    assert why_in_words(sent_with(claimed), declined) == [
        "The original return took out $5,000 of income as exempt by a treaty. I do not claim that exemption.",
        "State and local income taxes (Schedule A (Form 1040-NR), line 1a): $136 on the original return. It should be $210."]
    assert why_in_words(sent_with(declined), claimed) == [
        "I claim the exemption of $5,000 of income under Article 20 of the income tax treaty with China. The original return did not "
        "take it out.",   # Schedule OI takes the number of the article alone
        "Of the state income tax of $210, I deduct the $136 on wages that are taxed. The rest is on wages that are exempt by a treaty."]


def test_words_for_what_the_line_alone_would_not_say():
    # Two children, one with an ITIN: a count is no amount of dollars.
    kids = [common.child(name="Tara"), common.child(date(2018, 4, 4), name="Dev", has_ssn=False)]
    given = common.facts(common.w2("70000", "3000"), common.w2("10000", "100", "spouse"), status=common.JOINT, kids=kids,
                         **common.NUMBERS, **common.of("each", 2, **common.HOME, lived_with_you_in_us=True),
                         **{"dependent_2.has_itin_or_atin": True})
    both = module._reasons(run(sent_with(given, status="mfj", sched_8812={"4": 2, "5": 4400, "6": 0, "7": 0, "8": 4400}), given),
                           "married_filing_jointly", "married_filing_jointly", False)
    assert both[0] == "Number of qualifying children under age 17 (Schedule 8812, line 4): 2 on the original return. It should be 1."
    # The credit of 2024 on a return of 2025.
    given = common.facts(common.w2("88000", "9000"), status=common.HEAD, kids=[common.child()], **common.NUMBERS,
                         **common.of("each", 1, **common.HOME, lived_with_you_in_us=True), married_at_year_end=False)
    lower = run(sent_with(given, "sched_8812", status="hoh", f1040={"19": 2000}), given)
    assert module._reasons(lower, "head_of_household", "head_of_household", False)[0] == (
        "The child tax credit for 2025 is $2,200 for each child. The original return used $2,000.")
    # Bank interest and dividends on the front of Form 1040-NR: i1040nr (2025), Schedule NEC, lines 1 and 2.
    given = abroad.facts("China", STUDENT_PAY, w2("i", "Example Bank", "1099-INT", b1="300"),
                         w2("d", "Example Broker", "1099-DIV", b1a="400"), treaty_exemption="do_not_claim",
                         dividends_from_us_companies=True, treaty_investment_rates="claim", interest_from_bank_deposits=True)
    front = sent_with(given, "sched_nec", f1040nr={"2b": 300, "3b": 400, "23a": 0, "23d": 0})
    assert why_in_words(front, given) == [
        "Taxable interest of $300 is not taxed for a nonresident alien.",
        "Ordinary dividends of $400 belong on Schedule NEC (Form 1040-NR), not on line 3b.",
        "Tax on income not effectively connected with a U.S. trade or business (line 23a): $0 on the original return. It should be $40."]
    # Nothing was itemized: 210 of state tax and 200 of gifts.
    given = abroad.facts("Brazil", STUDENT_PAY, itemizable_items="gifts", charity_not_cash=Decimal(0),
                         itemized_amounts={"charity": Decimal(200)})
    assert why_in_words(sent_with(given, "sched_a_nr", f1040nr={"12": 0}), given) == [
        "The original return did not deduct state and local income taxes of $210 and gifts to U.S. charities of $200."]
    india = abroad.facts("India", STUDENT_PAY, **INDIA)
    claim, no = (answered(india, "treaty_standard_deduction", a) for a in ("claim", "do_not_claim"))
    assert why_in_words(sent_with(no), claim)[0] == (
        "I claim the standard deduction of $15,750 under Article 21(2) of the United States-India income tax treaty.")
    assert why_in_words(sent_with(claim), no)[0] == (
        "The original return used the standard deduction under Article 21(2) of the United States-India income tax treaty. I do not "
        "claim it.")


def test_a_switch_of_form_names_the_treaty():
    # Two forms are not compared line by line. 14,400 - 5,000 by Article 20(c) = 9,400, less the state tax on it, 137 x 9,400 /
    # 14,400 = 89, = 9,311; the middle of 9,300-9,350 is 9,325: 932.50 -> 933. Form 1040 had no tax and gave back all 1,100.
    given = abroad.facts("China", w2(b1="14400", b2="1100", b16="14400", b17="137"), treaty_exemption="claim")
    wrong = filed(l1a=14400, l1z=14400, l9=14400, l11a=14400, l11b=14400, l12e=15750, l14=15750, l15=0, l16=0, l18=0, l22=0,
                  l24=0, l25a=1100, l25d=1100, l33=1100, l34=1100, l35a=1100)
    history = FilingHistory(**PLAIN, refund_received=1100)
    draft = amendment_draft(run(wrong, given, history), wrong, history)
    assert (draft.switch, draft.missing, draft.result.bottom_line) == (True, [], -933)
    assert draft.explanation[:3] == [
        "Form 1040-NR attached, in place of the original Form 1040: I was a nonresident alien for 2025.",
        "I claim the exemption of $5,000 of income under Article 20 of the income tax treaty with China.",
        "Adjusted gross income: 14,400 -> 9,400 (-5,000)."]
    declined = answered(given, "treaty_exemption", "do_not_claim")
    assert not any("treaty" in point for point in amendment_draft(run(wrong, declined, history), wrong, history).explanation)


def test_an_education_credit_that_was_left_out():
    # American opportunity credit for 4,000 of costs: 2,000 + 25% x 2,000 = 2,500, 40% of it (1,000) paid out, 1,500 on Schedule 3.
    given = common.facts(common.w2("68000", "6800"), education_expenses=Decimal(4000), other_items=["education_costs"],
                         **common.AOTC, **common.NUMBERS)
    assert why_in_words(sent_with(given, "sched_3", "f8863", f1040={"20": 0, "29": 0}), given) == [
        "An education credit (Form 8863) of $1,500 was left off the original return.",
        "The refundable part of the American opportunity credit (Form 8863) of $1,000 was left off the original return."]


def test_a_draft_down_to_no_tax_at_all():
    """Too young for the earned income credit, wages of 14,000 and 500 withheld: below 15,750, so all of it comes back. Sent
    with 20,000 of wages: 4,275 x 10% = 427.50 -> 428, and 72 came back."""
    given = common.facts(common.w2("14000", "500"), birth_date=date(2003, 5, 1), **common.NUMBERS)
    sent = sent_with(given, f1040={**dict.fromkeys(("1a", "1z", "9", "11a", "11b"), 20000), "15": 4250,
                                   **dict.fromkeys(("16", "18", "22", "24"), 428), "34": 72, "35a": 72})
    # An own Form 1040-X brought it to 228 of tax. 200 more was to come, and has not: 228 + 200 = 500 - 72.
    columns = {**dict.fromkeys(("4a", "4b", "7", "10", "13", "14", "15"), 0), "1": 18000, "2": 15750, "6": 228, "12": 500}
    amended = dict(**OWN, refund_difference="not_yet_issued", **after(228, 500, 200, columns=columns))
    for more, bottom in ((PLAIN, 428), (amended, 228)):
        history = FilingHistory(filed_on=date(2026, 4, 1), refund_received=72, **more)
        result = run(sent, given, history)
        draft = amendment_draft(result, sent, history)
        assert (result.totals.still_open, draft.missing, draft.result.bottom_line) == (428, [], bottom)


def test_a_draft_takes_tax_alone_from_a_payment():
    # 385 back instead of 215 owed. The 215 and a penalty of 20 on line 38 were paid in August, with 6 of interest.
    given = facts()
    wrong = filed(**as_computed(given, **{**WRONG_WITHHOLDING, "l37": 235, "l38": 20}))
    silent = FilingHistory(**PLAIN, payments=[after_filing(241)])
    asked = amendment_draft(run(wrong, given, silent), wrong, silent)
    assert [(u.code, u.params) for u in asked.missing] == [("payment_interest_unknown", {"amount": 6})] and asked.result is None
    for named in (26, 6):
        history = FilingHistory(**PLAIN, payments=[after_filing(241, interest=named)])
        draft = amendment_draft(run(wrong, given, history), wrong, history)
        # Line 16: 215. 6,800 + 215 - 6,415 = 600.
        assert (sum(draft.result.line_16.values()), draft.result.refund) == (215, 600), named


# ── a tax treaty that the return uses ────────────────────────────────────────
def resident(country, *statuses, wages="31000", citizen=False, **answers):
    who = Residency(status="resident", country=country, statuses_in_year=list(statuses), citizen=citizen)
    return common.facts(common.w2(wages, "1900"), **answers).model_copy(update={"residency": who})


def answered(given, question, said):
    """``said``: the answer, "unknown" for "I don't know", or None for nothing."""
    key = f"taxpayer.{question}"
    answers = {k: v for k, v in given.answers.items() if k != key}
    return given.model_copy(update={"answers": answers if said in (None, "unknown") else {**answers, key: said},
                                    "unknown": [key] if said == "unknown" else []})


def settled_and_checked(sent, given, **more):
    """That return with its refund received or its tax paid, against the facts: its totals, a draft and the dates."""
    main = sent.forms["f1040" if sent.form == "1040" else "f1040nr"].lines
    back, owed = (main[n].amount if n in main else 0 for n in ("35a", "37"))
    history = FilingHistory(**{"filed_on": date(2026, 4, 1), "extended": False, "irs_changed": False, "amended_before": False,
                               "refund_received": back or 0, "payments": [with_return(owed)] if owed else [], **more})
    found = run(sent, given, history)
    return found.totals, amendment_draft(found, sent, history), {d.code for d in found.deadlines}


LEFT_OUT = "treaty_claim_left_out"
INDIAN = abroad.facts("India", STUDENT_PAY, claimed_as_dependent=False, blind=False)
FUND = income.facts("China", income.dividends(b1a="1000"), **income.US)


@pytest.mark.parametrize("given, question, by_treaty, without", [
    # 14,200 - 5,000 = 9,200, less 136 of the 210 of state tax: 9,064, at 9,075: 907.50 -> 908. 14,200 - 210 = 13,990, at
    # 13,975: 1,192.50 + 12% x 2,050 = 1,438.50 -> 1,439.
    (abroad.facts("China", STUDENT_PAY), "treaty_exemption", 908, 1439),
    (INDIAN, "treaty_standard_deduction", 0, 1439),         # 14,200 is below the standard deduction
    (FUND, "treaty_investment_rates", 100, 300),            # 10% of 1,000, or 30%
    (resident("China", "F-1"), "treaty_exemption", 1028, 1595),
])
def test_a_treaty_claim_nobody_has_decided_about_is_not_a_debt(given, question, by_treaty, without):
    """The return claims it. Until the person says here that they do or do not, the figures without it are no tax due."""
    sent = sent_with(answered(given, question, "claim"))
    for said_ in (None, "unknown"):
        totals, draft, dates = settled_and_checked(sent, answered(given, question, said_))
        assert (totals.as_filed.total_tax, totals.recomputed.total_tax, totals.difference) == (by_treaty, without, by_treaty - without)
        assert (totals.still_open, totals.direction, totals.connection, said(totals.notes)) == (None, None, [], [(LEFT_OUT,)])
        assert [m.code for m in draft.missing] == [LEFT_OUT] and draft.result is None and "interest_from" not in dates
    totals, draft, dates = settled_and_checked(sent, answered(given, question, "do_not_claim"))
    assert (totals.still_open, totals.direction, totals.notes) == (by_treaty - without, "pay", []) and "interest_from" in dates
    assert draft.missing == [] and draft.result.bottom_line == by_treaty - without
    assert settled_and_checked(sent, answered(given, question, "claim"))[0].still_open == 0


def test_a_treaty_claim_that_is_not_worked_out_here():
    no_file = abroad.facts("Kazakhstan", STUDENT_PAY)
    exempt = sent_with(answered(abroad.facts("China", STUDENT_PAY), "treaty_exemption", "claim"))
    at_15 = sent_with(income.facts("South Korea", income.dividends(b1a="1000"), **income.CLAIM))
    bare = sent_with(income.facts("South Korea", income.dividends(b1a="1000"), **income.CLAIM), "sched_nec")  # only line 23a: 150
    by_5000 = {"sched_1": {"8z": -5000, "9": -5000, "10": -5000}, "f1040": {
        "8": -5000, "9": 26000, "11a": 26000, "11b": 26000, "15": 10250, "16": 1028, "18": 1028, "22": 1028, "24": 1028, "34": 872, "35a": 872}}
    kazakh = income.facts("Kazakhstan", income.dividends(b1a="1000"), **income.US)
    for sent, given in ((exempt, no_file), (at_15, kazakh), (bare, kazakh),
                        *((sent_with(who, **by_5000), who) for who in (resident("China", "H-1B"), resident("Kazakhstan", "F-1")))):
        totals, draft, _ = settled_and_checked(sent, given)
        assert totals.difference < 0 and (totals.still_open, totals.direction) == (None, None)
        assert [m.code for m in draft.missing] == [LEFT_OUT]
    # A student who sent Form 1040 with 5,000 taken out on Schedule 1: 9,200, below the standard deduction, so all of the 980
    # came back. On Form 1040-NR without the treaty the tax is 1,439.
    student_, zero = abroad.facts("China", STUDENT_PAY), dict.fromkeys(("l15", "l16", "l18", "l22", "l24"), 0)
    minus = {"sched_1": {"8z": -5000, "9": -5000, "10": -5000}}
    whole = dict(l1a=14200, l1z=14200, l9=14200, l11a=14200, l11b=14200, l12e=15750, l14=15750, l25a=980, l25d=980, l33=980, l34=980,
                 l35a=980, **zero)
    with_it = settled_and_checked(filed(schedules=minus, **{**whole, "l8": -5000, **dict.fromkeys(("l9", "l11a", "l11b"), 9200)}), student_)[0]
    assert (with_it.difference, with_it.still_open, said(with_it.notes)) == (-1439, None, [(LEFT_OUT,)])
    # Without a claim on it, the figures say what they say, and the question about the treaty stays open beside them.
    assert settled_and_checked(filed(**whole), student_)[0].still_open == -1439
    # The same amount on a citizen's return is no treaty claim.
    citizen = resident(None, citizen=True)
    assert settled_and_checked(sent_with(citizen, **by_5000), citizen)[0].still_open == 1028 - 1595


def test_a_balance_that_no_treaty_claim_can_change():
    def open_(sent, given, **more):
        totals = settled_and_checked(sent, given, **more)[0]
        assert LEFT_OUT not in [n.code for n in totals.notes]
        return totals.still_open

    # The question is open and the return claims nothing: 100 too much of withholding on it is 100 to pay all the same.
    given = answered(abroad.facts("China", STUDENT_PAY), "treaty_exemption", None)
    assert open_(sent_with(given, f1040nr={"25a": 1080, "25d": 1080, "33": 1080, "37": 359}), given) == -100
    # Dividends that are not on the return at all, and a country without a treaty file here: 30% of 1,000.
    kazakh = income.facts("Kazakhstan", income.dividends(b1a="1000"), **income.US)
    assert open_(filed(form="1040-NR", l24=0, l33=0), kazakh) == -300
    # A sale at 5,100 on the return and 5,000 on Form 1099-B, less 2,500: 30% of 2,600 is 780, of 2,500 it is 750.
    sale = income.facts("Kazakhstan", income.GAIN, tax_home_in_us=True)
    more = {"9c": 2600, "13c": 2600, "14c": 780, "15": 780, "16.row1.d": 5100, "16.row1.g": 2600, "17g": 2600, "18": 2600}
    assert open_(sent_with(sale, sched_nec=more, f1040nr={"23a": 780, "23d": 780, "24": 780, "37": 780}), sale) == 30
    # The five years that the article with Korea gives are over: 10,000 at 10,025 is 1,002.50 -> 1,003, 12,000 at 12,025 is
    # 1,192.50 + 12.00 = 1,204.50 -> 1,205.
    late = korean(student("2017-08-15", (139, 365, 365, 366, 365, 60, 60, 60, 90)))
    sent = sent_with(late, f1040nr={"1a": 10000, "1z": 10000, "1k": 2000, "9": 10000, "11a": 10000, "11b": 10000, "15": 10000,
                                    "16": 1003, "18": 1003, "22": 1003, "24": 1003, "37": 903})
    assert open_(sent, late) == 1003 - 1205
    # Interest that the treaty with Canada frees is exempt here as well, on line 1k; and withholding 100 too high.
    given = income.facts("Canada", STUDENT_PAY, income.slip(b1="1", b2="700", b3a="04"), treaty_investment_rates="claim")
    assert compute_return(given).forms["f1040nr"]["1k"].amount == 700
    assert open_(sent_with(given, f1040nr={"25a": 1080, "25d": 1080, "33": 1080, "37": 359}), given) == -100


def test_a_treaty_claim_that_the_irs_has_turned_down_or_that_changes_nothing():
    given = abroad.facts("China", STUDENT_PAY)
    sent = sent_with(answered(given, "treaty_exemption", "claim"))
    # The IRS sent a bill for tax of 1,439, and it was paid: there is nothing left to decide. 1,439 - 980 + the 72 that were
    # refunded = 531.
    totals, draft, _ = settled_and_checked(sent, given, irs_changed=True, payments=[after_filing(531, interest=0)],
                                           irs_adjusted=IrsAdjusted(total_tax=1439, total_payments=980, owed=531))
    assert (totals.difference, totals.still_open) == (0, 0)
    assert said(totals.notes) == [("bill_includes_refund", 72), ("already_changed_by_irs",)]
    # 15,000 of pay is below the standard deduction, with the treaty and without. A draft would still give the claim up.
    low = resident("China", "F-1", wages="15000", ssn_valid_for_work=False)
    totals, draft, _ = settled_and_checked(sent_with(answered(low, "treaty_exemption", "claim")), low)
    assert (totals.difference, totals.still_open, said(totals.notes)) == (0, 0, [(LEFT_OUT,)])
    assert [m.code for m in draft.missing] == [LEFT_OUT]


# ── the lines a draft needs ──────────────────────────────────────────────────
def settled(whole=False, form="1040", **typed):
    lines, missing = module._Filed(filed(whole=whole, form=form, **typed), 2025), module._Unables()
    main = module._MAIN[form]
    found, fits = module._original(lines, main, module._X_LINES[main], missing)
    return [u.params["line"] for u in missing], fits, found


FIRST = dict(l1a=68000, l9=68000, l11a=68000, l12e=15750, l15=52250, l16=6415, l24=6415, l25a=6800, l25d=6800, l33=6800)


def test_only_what_the_printed_sums_leave_open_is_asked_for():
    # The twelve lines the page asks for first. 25d is all of 33 and 12e all of 14, so nothing else can be in those sums.
    assert {k.line for k in KEY_LINES["f1040"] if k.first} == {n.removeprefix("l") for n in FIRST} | {"34", "37"}
    asked, fits, found = settled(**FIRST, l34=385)
    assert (asked, fits) == (["17", "21", "23", "36", "38"], True)
    assert {n: found[n] for n in ("13a", "13b", "26", "28", "31", "32")} == dict.fromkeys(("13a", "13b", "26", "28", "31", "32"), 0)
    # Owed: no refund, so nothing is kept for the next year, and line 37 shows that there is no penalty in it.
    owed = {**FIRST, "l25a": 6200, "l25d": 6200, "l33": 6200, "l37": 215}
    asked, fits, found = settled(**owed)
    assert (asked, fits) == (["17", "21", "23"], True) and (found["36"], found["38"], found["35a"]) == (0, 0, 0)
    assert settled(**{**owed, "l37": 235})[2]["38"] == 20                         # what is over the tax is line 38
    # All blank, and every line is there.
    asked, fits, found = settled(**FIRST, l34=385, l17=0, l21=0, l23=0, l36=0, l38=0)
    assert asked == [] and fits and set(found) == set(module._X_LINES["f1040"]) and (found["18"], found["22"], found["35a"]) == (6415, 6415, 385)


@pytest.mark.parametrize("changed", [
    {"l24": 5915, "l34": 885},      # 500 of credits are somewhere
    {"l33": 7000, "l34": 585},      # 200 of other payments
    {"l15": 50250},                 # 2,000 of other deductions
    {"l35a": 300},                  # 85 on line 36 or 38
])
def test_lines_that_cannot_all_be_blank(changed):
    asked, fits, _ = settled(**{**FIRST, "l34": 385, **changed})
    assert asked and not fits


def test_the_lines_of_form_1040nr():
    nr = dict(l1a=40000, l9=40000, l11a=40000, l12=1500, l15=38500, l16=4385, l24=4385, l25a=4600, l25d=4600, l33=4600, l34=215)
    asked, fits, found = settled(form="1040-NR", **nr)
    assert (asked, fits) == (["21", "23a", "23b", "23c", "36", "38"], True) and found["14"] == 1500
    # 30 of tax beside line 16, which one of these has to show.
    assert settled(form="1040-NR", **{**nr, "l24": 4415, "l34": 185})[1] is False


# ── a plain account ──────────────────────────────────────────────────────────
class Story:
    """What can happen to a return, and an account that knows no rule but plus and minus: every event is one posting, tax and
    refunds with +, payments with -. Written apart from checkup.py, which only learns what a person would type."""

    def __init__(self, seed):
        self.draw = random.Random(seed)
        self.account, self.payments, self.refunds, self.debt, self.waiting = [], [], 0, 0, 0
        self.day, some = date(2026, 4, 1), self.some
        tax = self.draw.randrange(4000, 20000)
        paid_in = tax + some(-1, 0, 1)
        over = max(0, paid_in - tax)
        self.applied = self.draw.randrange(over + 1) if self.chance(.3) else 0
        self.penalty = min(self.draw.randrange(5, 200), over - self.applied if over else 200) if self.chance(.25) else 0
        self.extension = self.draw.randrange(100, 1000) if self.chance(.2) and paid_in > 1000 else 0
        self.counts_line_38, self.silent = self.chance(.7), self.chance(.4)
        self.sent, self.left_38 = (tax, paid_in), min(self.penalty, max(0, tax + self.penalty - paid_in))
        self.account += [tax, -paid_in, self.penalty, self.applied]
        if self.balance > 0 and self.chance(.75):
            self.pay(self.balance if self.chance(.7) else self.draw.randrange(1, self.balance + 1), "with_return")
        self.refund(may_wait=True)
        if not self.waiting and self.balance > 0 and self.chance(.4):
            self.bill()
        self.changes = self.draw.choice([(), (), ("own",), ("irs",), ("own", "irs")])
        self.paper = {}
        for n, who in enumerate(self.changes):
            new = max(100, tax + some(0, 1, 1, -1)), max(1000, paid_in + some(0, 0, 1, -1))
            self.account += [new[0] - tax, paid_in - new[1]]
            (tax, paid_in), self.waiting, self.paper = new, 0, {}
            if self.balance < 0:
                self.paper = {"overpaid": -self.balance}
                self.refund(may_wait=n + 1 == len(self.changes) and not self.debt)
            elif self.balance > 0:
                owed = self.balance
                self.paper = {"owed": owed + self.bill() * (who == "irs")}  # Form 1040-X has no interest on it
        self.changed = tax, paid_in
        self.asked = max(0, self.balance) if "irs" in self.changes else 0  # what the last letter still wants to have
        self.right = self.changed if self.chance(.5) else (max(100, tax + some(0, 1, -1)), max(1000, paid_in + some(0, 1, -1)))
        self.account += [self.right[0] - tax, paid_in - self.right[1]]
        self.open = -self.balance

    def chance(self, share):
        return self.draw.random() < share

    def some(self, *signs):
        return self.draw.choice(signs) * self.draw.randrange(20, 3900)

    @property
    def balance(self):
        total = 0
        for amount in self.account:
            total += amount
        return total

    def pay(self, amount, kind, interest=0):
        """The tax first, then the penalty of the return, then the interest."""
        line_38 = min(self.left_38, max(0, amount - interest - (self.balance - self.left_38)))
        self.left_38 -= line_38
        self.account.append(interest - amount)
        self.payments.append((kind, amount, self.day, interest, interest + line_38 * self.counts_line_38))
        self.day += timedelta(days=self.draw.randrange(1, 40))

    def bill(self):
        owed = self.balance
        interest = min(owed // 2, self.draw.choice([0, self.draw.randrange(2, 90), self.draw.randrange(2, 2000)]))
        parts = self.draw.choice([(owed + interest,), (owed + interest,), (self.draw.randrange(1, owed + 1),), ()])
        if self.chance(.2):
            parts = self.draw.randrange(1, owed + 1),
            parts += (owed + interest - parts[0],)
        for amount in filter(None, parts):
            self.pay(amount, "after_filing", max(0, amount - self.balance))
        return interest

    def refund(self, may_wait):
        back = -self.balance
        if back <= 0:
            return
        if may_wait and self.chance(.15):
            self.waiting = back
            return
        if not self.debt and self.chance(.15):
            self.debt = self.draw.randrange(1, back + 1)
        self.account.append(back)
        self.refunds += back

    def told(self):
        kinds = {"with_return": True, "after_filing": self.silent}
        extension = self.extension if self.changed[1] in (self.sent[1], self.right[1]) and self.chance(.5) else 0
        return dict(
            irs_changed="irs" in self.changes, amended_before="own" in self.changes, refund_received=self.refunds - self.debt,
            refund_difference="treasury_offset" if self.debt else "not_yet_issued" if self.waiting else None,
            payments=[TaxPayment(kind=kind, amount=amount, paid_on=day, interest=None if kinds[kind] else named)
                      for kind, amount, day, _, named in self.payments],
            irs_adjusted=IrsAdjusted(total_tax=self.changed[0], total_payments=self.changed[1] - extension,
                                     **(self.paper if self.chance(.7) else {})) if self.changes else None)

    @property
    def hidden(self):
        return sum(interest for *_, interest, _ in self.payments) if self.silent else 0


def test_the_balance_is_that_of_a_plain_account(money):
    """Nothing settled is called open, nothing open is called settled, and an amount that is not named says why."""
    known = silent = letters = 0
    for seed in range(400):
        story = Story(seed)
        history = story.told()
        result = money(story.sent, story.right, history, applied=story.applied, penalty=story.penalty, extension=story.extension)
        t, notes = result.totals, {n.code: n.params for n in result.totals.notes}
        about = (seed, history, t)
        assert t.difference == (story.right[1] - story.right[0]) - (story.changed[1] - story.changed[0]), about
        if t.still_open is None:
            # Interest that nobody named, or a refund between two changes, or one of two that went to a debt.
            interest = "payment_may_hold_interest" in notes
            assert interest and story.silent or {"refund_offset_unclear", "refund_difference_unexplained"} & unable(result), about
            assert interest or story.debt or len(story.changes) == 2, about
            silent += interest
            continue
        if "interest_not_answered" in notes:  # the least that is open, and it says so
            assert t.still_open <= 0 and 0 <= t.still_open - story.open <= story.hidden, about
        else:
            known += 1
            assert t.still_open == story.open, about
        outcome = t.recomputed.outcome.amount * (-1 if t.recomputed.outcome.kind == "owed" else 1)
        assert t.still_open == outcome + (t.paid or 0) - t.interest - t.refund_received - t.refund_offset, about
        assert "bill_not_explained" not in notes or story.silent, about
        letter = [h.params for h in t.connection if h.code == "irs_bill_not_owed"]
        connection = [h for h in t.connection if h.code != "irs_bill_not_owed"]
        if t.connection and "interest_not_answered" not in notes:  # of what the letter wants, what nobody owes
            spared = min(story.asked, story.asked + story.open)
            assert letter == ([{"bill": story.asked, "amount": spared}] if spared > 0 else []), about
            letters += bool(letter)
        if connection and not (letter and t.still_open == sum(h.params["amount"] for h in connection if h.code == "on_its_way")):
            leads, last = {h.code: h.params["amount"] for h in connection[:-1]}, connection[-1]
            gone = sum(leads.get(n, 0) for n in ("received", "used_for_debt", "on_its_way")) - leads.get("paid", 0)
            to_person = last.params.get("refund", -last.params.get("owed", -last.params.get("after", 0) if not leads else 0))
            amount = {"refund_more": 1, "owed_less": 1, "refund_less": -1, "owed_more": -1}.get(last.code, 0) * last.params.get("amount", 0)
            assert last.code == "nothing_moves" or not leads or to_person - gone == amount, about
    assert known > 250 and silent > 15 and letters > 5


def test_every_line_left_blank_is_a_cause_of_nothing():
    # The refund 385 with 85 for 2026 and interest of 410 left out: 52,660 taxable, at 52,675: 6,502.50 -> 6,503. Only the
    # interest is a cause, not the choice of line 36.
    given = facts(w2(b1="68000.00", b2="6800.00"), bank("a", "410.00"), **BANK)
    wrong = filed(**as_computed(facts(), l36=85, l35a=300))
    found = run(wrong, given, FilingHistory(**PLAIN, refund_received=300))
    assert {line for line, reasons in why(found).items() if any(isinstance(r, str) for r in reasons)} == {"2b"}
    assert "36" not in why(found) and held(found) == (-88, -88, "pay")
