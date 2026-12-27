"""The checkup: whose return it is, why a line differs, and Social Security and Medicare tax. Every expected figure is worked
by hand beside it from the 2025 forms, instructions and publications. All data is invented."""
from datetime import date
from decimal import Decimal as D

import pytest
import test_compute_common as common
import test_compute_dual_status as split
import test_compute_nonresident as abroad
from test_checkup import (  # noqa: F401 - the fixture works by being imported
    H1B,
    JAN1,
    W2_FICA,
    _read_the_law_once,
    fica,
    filed,
    run,
    unable,
    w2,
)
from test_compute_facts import TOLD, W2, a, alien, plain
from test_compute_household import ALONE, APART, SEVERAL, answered, head_beside_a_spouse_abroad, itemizing, person, row, through_a_parent

from hand_cases import TODAY
from taxfill_core import residency
from taxfill_core.checkup import CheckupFacts, FicaPart, FilingHistory, Period, TaxPayment, amendment_draft, checkup, checkup_facts
from taxfill_core.compute.models import Problem
from taxfill_core.compute_return import Residency, compute_return, likely_lines
from taxfill_core.entered_documents import create_document
from taxfill_core.filed_return import as_filed, load_filed_return, save_filed_return, save_history
from taxfill_core.read_return import KEY_LINES
from taxfill_core.return_answers import return_questions, save_return_answer
from taxfill_core.workspace import Workspace, WorkspaceConflictError


def notes(result):
    return {n.code for n in result.computed.notes}


def money(result):
    t = result.totals
    return t.recomputed.total_tax, t.recomputed.total_payments, t.difference


# ── head of household beside a nonresident spouse ────────────────────────────
def married_head(tmp_path, taxes=0, mortgage=0, **given):
    given = head_beside_a_spouse_abroad(2025, **given)
    return answered(tmp_path, itemizing(given, mortgage, taxes) if taxes or mortgage else given)[0].facts


def test_state_taxes_over_half_of_the_limit_on_a_return_that_was_sent(tmp_path):
    # 28,000 of property tax and 10,000 of mortgage interest. The return has line 5e by the words of the instructions, 28,000. By
    # IRC 164(b)(6) it is 20,000: 30,000 in all, so 90,000 - 30,000 = 60,000 and not 52,000 -> 6,863 instead of 5,903.
    given = married_head(tmp_path, 28000, 10000, wages=90000, withheld=9000)
    lines = {f"l{n}": x.amount for n, x in compute_return(given).forms["f1040"].items()}
    assert (lines["l12e"], lines["l16"], lines["l34"]) == (30000, 6863, 9000 - 4663)
    lines |= dict(l12e=38000, l14=38000, l15=52000, l16=5903, l18=5903, l22=3703, l24=3703, l34=5297, l35a=5297)
    whole = {"5b": 28000, "5d": 28000, "5e": 28000, "7": 28000, "8a": 10000, "8e": 10000, "10": 10000, "17": 38000}
    found = run(filed(status="hoh", schedules={"sched_a": whole}, **lines), given)
    assert found.totals.difference == 4337 - 5297
    assert {(d.form, d.line): [(r.code, r.params) for r in d.reasons] for d in found.line_diffs}["sched_a", "5e"] == [
        ("state_tax_limit", {"limit": 20000})]


def test_the_standard_deduction_beside_a_nonresident_spouse_on_a_return_that_was_sent(tmp_path):
    # The reason is the answer about the spouse, and not a box for age or blindness.
    for name, says, sent, right, questions in (
            ("itemizes", {"taxpayer.spouse_itemizes": True}, 23625, 0, ["taxpayer.spouse_itemizes"]),
            ("blind", {"taxpayer.blind": True}, 25625, 25225, ["taxpayer.marital_status", "taxpayer.apart_last_six_months"]),
            ("spouse", {"spouse.blind": True, **ALONE}, 23625, 25225, ["taxpayer.spouse_no_income_not_filing"])):
        given = married_head(tmp_path / name, wages=60000, says=says, spouse_born="1985-03-03")
        lines = {f"l{n}": x.amount for n, x in compute_return(given).forms["f1040"].items()}
        assert lines["l12e"] == right
        found = run(filed(status="hoh", **{**lines, "l12e": sent, "l14": sent, "l15": 60000 - sent}), given)
        assert [(r.code, r.params) for d in found.line_diffs if d.line == "12e" for r in d.reasons] == [
            ("answers_differ", {"questions": questions})], name
    apart = married_head(tmp_path / "apart", wages=60000, says={"taxpayer.blind": True, **APART})
    assert compute_return(apart).forms["f1040"]["12e"].amount == 25625
    # Six months apart, and the own home paid for by somebody else: that answer alone leaves the filer married.
    given = answered(tmp_path / "cost", through_a_parent(2025, row("child", "1995-05-05"), says={
        **SEVERAL, "taxpayer.spouse_itemizes": False, "taxpayer.blind": True, "taxpayer.paid_home_cost": False}))[0].facts
    lines = {f"l{n}": x.amount for n, x in compute_return(given).forms["f1040"].items()}
    assert lines["l12e"] == 25225
    found = run(filed(status="hoh", **{**lines, "l12e": 25625, "l14": 25625, "l15": 34375}), given)
    assert [r.params for d in found.line_diffs if d.line == "12e" for r in d.reasons] == [{"questions": ["taxpayer.paid_home_cost"]}]


def test_itemized_deductions_below_the_standard_deduction_of_the_return(tmp_path):
    # "Come to more" is said only of more. A spouse who itemizes leaves no standard deduction (IRC 63(c)(6)(A) and (g)), so 6,000 of
    # own costs count; by the married amount for blindness (63(f)(3)) 25,225 are less than 25,400, and the chart has 25,625.
    itemizes, blind = {"taxpayer.spouse_itemizes": True}, {"taxpayer.blind": True}
    separate = person(wages=60000, marital="married", spouse="abroad", status="married_filing_separately",
                      says={**itemizes, "taxpayer.spouse_no_income_not_filing": False})
    alone = common.facts(common.w2("60000", "7000"), itemizable_items="yes", mortgage_fully_deductible=True,
                         itemized_amounts={"mortgage_interest": D(17000)})
    own = ["taxpayer.birth_date", "taxpayer.blind"]

    def older(born, folder, says):
        # 15,750 and 1,600 for a spouse of 65 or older who had no income (IRC 63(f)(1)(B), 151(b); Pub. 501 (2025), p. 23): 17,350.
        # Here the spouse does not count, and 16,000 of own costs are more than 15,750.
        given = person(wages=60000, marital="married", spouse="citizen", status="married_filing_separately", spouse_born=f"{born}-03-03", says=says)
        return answered(tmp_path / folder, itemizing(given, 16000))[0].facts

    for name, given, status, sent, right, code, params in (
            ("head", married_head(tmp_path / "head", 0, 6000, wages=60000, says=itemizes), "hoh", 23625, 6000,
             "answers_differ", {"questions": ["taxpayer.spouse_itemizes"]}),
            ("separate", answered(tmp_path / "separate", itemizing(separate, 6000))[0].facts, "mfs", 15750, 6000,
             "answers_differ", {"questions": ["taxpayer.spouse_itemizes"]}),
            ("the spouse's box", older(1955, "income", {"taxpayer.spouse_no_income_not_filing": False}), "mfs", 17350, 16000,
             "answers_differ", {"questions": [*own, "taxpayer.spouse_no_income_not_filing"]}),
            ("a young spouse", older(1985, "young", ALONE), "mfs", 17350, 16000,
             "answers_differ", {"questions": [*own, "taxpayer.spouse_no_income_not_filing", "spouse.birth_date", "spouse.blind"]}),
            ("somebody's dependent", older(1955, "claimed", {**ALONE, "spouse.claimed_as_dependent": True}), "mfs", 17350, 16000,
             "answers_differ", {"questions": [*own, "taxpayer.spouse_no_income_not_filing", "spouse.claimed_as_dependent"]}),
            ("blind", married_head(tmp_path / "blind", 0, 25400, wages=60000, says=blind), "hoh", 25625, 25400,
             "answers_differ", {"questions": ["taxpayer.marital_status", "taxpayer.apart_last_six_months"]}),
            ("more", married_head(tmp_path / "more", 0, 25700, wages=60000, says=blind), "hoh", 25625, 25700,
             "itemized_deduction_larger", {"standard": 25625, "expected": 25700}),
            ("a box too many", alone, "single", 17750, 17000, "answers_differ", {"questions": ["taxpayer.birth_date", "taxpayer.blind"]}),
            ("another status", alone, "hoh", 23625, 17000, "filing_status_differs", {"filed": "head_of_household", "expected": "single"})):
        lines = {f"l{n}": x.amount for n, x in compute_return(given).forms["f1040"].items()}
        assert lines["l12e"] == right, name
        found = run(filed(status=status, **{**lines, "l12e": sent, "l14": sent, "l15": 60000 - sent}), given)
        assert [(r.code, r.params) for d in found.line_diffs if d.line == "12e" for r in d.reasons] == [(code, params)], name


def test_the_limit_for_state_taxes_behind_a_standard_deduction(tmp_path):
    # 28,000 of property tax count up to 20,000 (IRC 164(b)(6)(B)), and 23,625 are more. 66,375 -> 1,700 + 5,742 + 22% x 1,525 =
    # 7,778 with the row's middle. The return took 28,000: 62,000 -> 1,700 + 12% x 45,025 = 7,103, so 675 less come back.
    given = married_head(tmp_path / "head", 28000, wages=90000, withheld=9000)
    lines = {f"l{n}": x.amount for n, x in compute_return(given).forms["f1040"].items()}
    assert (lines["l12e"], lines["l16"], lines["l34"]) == (23625, 7778, 9000 - 5578)
    lines |= dict(l12e=28000, l14=28000, l15=62000, l16=7103, l18=7103, l22=4903, l24=4903, l34=4097, l35a=4097)
    half = {"limit": 20000, "itemized": 20000, "expected": 23625, "half": True}
    whole = {"5b": 28000, "5d": 28000, "5e": 28000, "7": 28000, "17": 28000}
    for schedules in ({"sched_a": whole}, None):  # and where Schedule A was not entered
        found = run(filed(status="hoh", schedules=schedules, **lines), given)
        assert found.totals.difference == -675
        assert causes(found)["f1040.12e"] == [("itemized_over_state_tax_limit", half)]
    # Gifts that nobody entered here leave more than the standard deduction also with the limit: that is not the reason.
    more = {**whole, "11": 5000, "14": 5000, "17": 33000}
    found = run(filed(status="hoh", schedules={"sched_a": more}, **{**lines, "l12e": 33000}), given)
    assert causes(found)["f1040.12e"] == [("itemized_on_return", {})]
    # Somebody unmarried: 41,000 leave 40,000 with the limit, more than the standard deduction too.
    alone = common.facts(common.w2("90000", "9000"))
    found = run(filed(schedules={"sched_a": {**whole, "5b": 41000, "5d": 41000, "5e": 41000, "7": 41000, "17": 41000}},
                      l1a=90000, l1z=90000, l9=90000, l11a=90000, l11b=90000, l12e=41000), alone)
    assert causes(found)["f1040.12e"] == [("itemized_on_return", {})]


# ── the First-Year Choice of a return that was sent ──────────────────────────
def changed_status(country, since):
    """F-1 until September 30, 2025, H-1B from October 1, here to this day. 92 days count in 2025, so 2026 needs 183 - 92/3 =
    152 1/3: met on its 153rd day, June 2."""
    periods = [{"status": "F-1", "start": since, "end": "2025-09-30"}, {"status": "H-1B", "start": "2025-10-01", "end": None}]
    first = date.fromisoformat(since)
    days = {y: (date(y, 12, 31) - max(first, date(y, 1, 1))).days + 1 for y in range(first.year, 2026)}
    result = residency.classify(periods, days, 2025, first_us_entry=since, stays=[(first, TODAY)], following_year_days=356,
                                prior_year_resident=False)
    assert result.classification == "nonresident" and result.first_year_choice.available
    return Residency(status="nonresident", country=country, statuses_in_year=["F-1", "H-1B"], result=result.model_dump(mode="json"),
                     next_year_test_met_on=date(2026, 6, 2))


MADE = {"first_year_choice": "make", "first_year_choice_last_year": False, "foreign_accounts": False, "foreign_trust": False,
        "dividends_from_us_companies": True,
        "dividend_adjustments": False, "interest_adjustments": False, "interest_from_bank_deposits": True}


def test_no_choice_after_form_1040_nr():
    # Wages 90,000 less state tax 4,950 = 85,050. Row 85,050-85,100, middle 85,075: 5,578.50 + 22% x 36,600 = 13,630.50 ->
    # 13,631. Dividends 20,000 x 30% = 6,000. Together 19,631; 13,000 was withheld, 6,631 is owed. The return says the same.
    given = abroad.facts(
        "Vietnam", w2(b1="90000", b2="13000", b17="4950", b16="90000"), w2("d", "Example Broker", "1099-DIV", b1a="20000", b1b="20000"),
        residency=changed_status("Vietnam", "2022-08-16"), nonresident_period_wages=D(65000), nonresident_period_withholding=D(9400),
        nonresident_period_state_tax=D(3575), nonresident_period_dividends=D(0), **MADE)
    lines = dict(l1a=90000, l1z=90000, l9=90000, l11a=90000, l11b=90000, l12=4950, l14=4950, l15=85050, l16=13631, l18=13631,
                 l22=13631, l23a=6000, l24=19631, l25a=13000, l25d=13000, l33=13000, l37=6631)
    for said in ("make", "do_not_make", None):
        answers = {**given.answers, "taxpayer.first_year_choice": said}
        given = given.model_copy(update={"answers": {k: v for k, v in answers.items() if v is not None}})
        found = run(filed(form="1040-NR", **lines), given, FilingHistory(filed_on=date(2026, 4, 8)))
        assert (found.form_check.code, found.form_check.expected, found.form_check.conditions) == ("same_form", "1040-NR", [])
        assert money(found) == (19631, 13000, 0) and found.totals.code == "no_difference"
        assert "first_year_choice_closed" in notes(found) and "first_year_choice_available" not in notes(found)


def test_a_choice_sent_too_early_leaves_a_nonresident_and_the_figures_too():
    # Sent: 102,000 + 4,000 of interest - 15,750 = 90,250, tax 14,775; 15,200 withheld, 425 back.
    # A nonresident owes nothing on bank interest (IRC 871(i)): 102,000 - state tax 5,600 = 96,400. Row 96,400-96,450, middle
    # 96,425: 5,578.50 + 22% x 47,950 = 16,127.50 -> 16,128. 15,200 - 16,128 = 928 owed: 1,353 more than the return says.
    given = abroad.facts(
        "China", w2(b1="102000", b2="15200", b17="5600", b16="102000"), w2("i", "Example Bank", "1099-INT", b1="4000"),
        residency=changed_status("China", "2021-08-12"), nonresident_period_wages=D(75000), nonresident_period_withholding=D(11200),
        nonresident_period_state_tax=D(4100), nonresident_period_interest=D(3000), treaty_exemption="do_not_claim", **MADE)
    sent = filed(l1a=102000, l1z=102000, l2b=4000, l9=106000, l11a=106000, l11b=106000, l12e=15750, l14=15750, l15=90250, l16=14775,
                 l18=14775, l22=14775, l24=14775, l25a=15200, l25d=15200, l33=15200, l34=425, l35a=425)
    early = run(sent, given, FilingHistory(filed_on=date(2026, 3, 12)))
    assert (early.form_check.code, early.form_check.expected, early.form_check.residency) == ("other_form", "1040-NR", "nonresident")
    assert early.form_check.conditions == ["first_year_choice_too_early", "no_standard_deduction_nonresident"]
    assert (early.computed.form, *money(early)) == ("1040-NR", 16128, 15200, -1353)
    # In time, it splits the year: 102,000 + 1,000 of interest since October 1 - 5,600 = 97,400. Middle 97,425: 5,578.50 +
    # 22% x 48,950 = 16,347.50 -> 16,348. No standard deduction in such a year.
    in_time = run(sent, given, FilingHistory(filed_on=date(2026, 6, 2)))
    assert (in_time.form_check.code, in_time.form_check.conditions) == ("dual_status_statement", [])
    assert money(in_time) == (16348, 15200, -1573)
    # Nobody knows the day: the same figures, and what they hang on.
    unknown = run(sent, given)
    assert (unknown.form_check.conditions, unknown.form_check.test_met_on) == (["first_year_choice_day_unknown"], date(2026, 6, 2))
    # No, or no answer: Form 1040 fits only with the choice.
    for said, code in (("do_not_make", "first_year_choice_not_made"), (None, "first_year_choice_not_recorded")):
        answers = {k: v for k, v in {**given.answers, "taxpayer.first_year_choice": said}.items() if v is not None}
        found = run(sent, given.model_copy(update={"answers": answers}), FilingHistory(filed_on=date(2026, 6, 2)))
        assert found.form_check.conditions == [code, "no_standard_deduction_nonresident"]
        assert money(found) == (16128, 15200, -1353) and "first_year_choice_available" not in notes(found)
    # Days keep nobody here from the choice, so none are named.
    assert found.form_check.choice_closed is None


@pytest.mark.parametrize("today", [date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1), date(2028, 2, 1)])
@pytest.mark.parametrize("sent_on, made, conditions", [
    ("2026-04-10", "too_early", ["first_year_choice_too_early"]), ("2026-06-02", "made", [])])
def test_a_first_year_choice_sent_too_early_stays_so_after_the_year(today, sent_on, made, conditions, tmp_path):
    # F-1 until September 30, 2025, then H-1B: 183 - 92/3 = 153 days of 2026 are needed, June 2. On December 31 that year is over and
    # its days are a total like any other, and "until such time as he has satisfied the substantial presence test for the year
    # following" (26 CFR 301.7701(b)-4(c)(3)(v)(A)) still means June 2.
    profile, interview = plain()
    alien(profile, interview, [("F-1", "student", "2021-08-15", "2025-09-30"), ("H-1B", None, "2025-10-01", None)])
    interview["return_answers"] |= {f"taxpayer.{k}": v for k, v in {
        "worked_outside_us": False, "first_year_choice": "make", "first_year_choice_last_year": False, "nonresident_period_wages": "0",
        "nonresident_period_withholding": "0", "nonresident_period_state_tax": "0"}.items()}
    ws = Workspace.open(tmp_path, 2025)
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    create_document(ws, kind="W-2", payer="Example Systems", boxes=W2)
    kept = save_filed_return(ws, {"form": "1040", "filing_status": "single", "lines": {"f1040": {
        "1a": {"state": "amount", "amount": "68000"}}}}, revision=ws.filed_revision())
    save_history(ws, {"filed_on": sent_on}, revision=kept.revision, today=today)
    given, record = checkup_facts(ws, today=today), load_filed_return(ws)
    form = checkup(as_filed(record.filed, 2025), given, record.history.facts(), today=today).form_check
    assert given.choice_sent == made and [c for c in form.conditions if c.startswith("first_year")] == conditions
    assert form.expected == ("1040-NR" if conditions else "1040")


def choice_closed(periods, stays, following=0, prior=False):
    """FormCheck.choice_closed for a Form 1040 with these statuses and these stays."""
    stays = [(date.fromisoformat(a), date.fromisoformat(b)) for a, b in stays]
    first = stays[0][0]
    days = {y: sum((min(b, date(y, 12, 31)) - max(a, date(y, 1, 1))).days + 1 for a, b in stays
                   if a <= date(y, 12, 31) and b >= date(y, 1, 1)) for y in range(first.year, 2026)}
    result = residency.classify([{"status": s, "start": a, "end": b} for s, a, b in periods], days, 2025,
                                first_us_entry=first.isoformat(), stays=stays, following_year_days=following, prior_year_resident=prior)
    assert result.classification == "nonresident" and not result.first_year_choice.available
    given = CheckupFacts(year=2025, residency=Residency(status="nonresident", result=result.model_dump(mode="json")))
    found = run(filed(l1a=60000, l12e=0), given).form_check
    assert run(filed(form="1040-NR", l1a=60000), given).form_check.choice_closed is None
    return found.choice_closed and (found.choice_closed.code, found.choice_closed.params)


def test_the_days_that_keep_somebody_from_the_choice():
    # Pub. 519 (2025) p. 10: 31 days in a row, and 75% of the days from their first to December 31, with up to 5 days of
    # absence as presence. From September 3 there are 28 + 31 + 30 + 31 = 120 days, so 90. Here from September 3 to October 31
    # (28 + 31 = 59) and from December 10 on (22): 81, and 5 are 86. From October 1 no other 31 days in a row do better:
    # 31 + 22 + 5 = 58 of 92.
    h1b = [("H-1B", "2025-09-03", None)]
    assert choice_closed(h1b, [("2025-09-03", "2025-10-31"), ("2025-12-10", "2026-12-22")]) == (
        "days_to_year_end", {"days": 86, "needed": 90, "window": 120})
    # November 1 to 25 and from December 6 on: 26 days at most without a break.
    assert choice_closed([("H-1B", "2025-11-01", None)], [("2025-11-01", "2025-11-25"), ("2025-12-06", "2026-12-22")]) == (
        "days_in_a_row", {"days": 26, "needed": 31})
    # Here for all of the last 62 days, gone on April 30, 2026: 120 + 62 / 3 = 140 2/3, below 183.
    assert choice_closed([("H-1B", "2025-11-01", None)], [("2025-11-01", "2026-04-30")], following=120) == ("next_year_test_not_met", {})
    # A student all year is here as an exempt individual on every day, so nobody thinks of the choice.
    assert choice_closed([("F-1", "2024-08-15", None)], [("2024-08-15", "2026-12-22")]) is None


def test_the_choice_on_a_late_return():
    # Treas. Reg. 301.7701(b)-4(c)(3)(v): the statement goes with the return for the year. June 2, 2026 is the first day it can
    # be made, October 15 the last with an extension.
    given = abroad.facts(
        "China", w2(b1="102000", b2="15200", b17="5600", b16="102000"), residency=changed_status("China", "2021-08-12"),
        nonresident_period_wages=D(75000), nonresident_period_withholding=D(11200), nonresident_period_state_tax=D(4100),
        treaty_exemption="do_not_claim", **{k: v for k, v in MADE.items() if k.startswith("f")})
    made = given.model_copy(update={"answers": {**given.answers, "taxpayer.first_year_choice": "make"}})
    no = given.model_copy(update={"answers": {**given.answers, "taxpayer.first_year_choice": "do_not_make"}})

    def late(who, day, extended, disaster=False, abroad=False):
        found = run(filed(l1a=102000), who, FilingHistory(filed_on=day, extended=extended, disaster=disaster, abroad=abroad))
        return [(u.code, u.params["due"]) for u in found.unable if u.code.startswith("first_year_choice_")]
    assert late(made, date(2026, 10, 15), True) == late(made, None, False) == late(no, date(2026, 11, 30), False) == []
    assert late(made, date(2026, 11, 30), True) == [("first_year_choice_late", "2026-10-15")]
    assert late(made, date(2026, 11, 30), False) == [("first_year_choice_late", "2026-04-15")]
    # Somebody who lived abroad can have had more time than that.
    assert late(made, date(2026, 11, 30), True, abroad=None) == [("first_year_choice_may_be_late", "2026-10-15")]
    # Late by April 15, and in time if there was an extension until October 15 or, in some places, more time for a disaster.
    assert late(made, date(2026, 9, 30), None) == [("first_year_choice_may_be_late", "2026-04-15")]
    assert late(made, date(2026, 11, 30), None) == [("first_year_choice_late", "2026-04-15")]
    assert late(made, date(2026, 11, 30), True, None) == [("first_year_choice_may_be_late", "2026-10-15")]


@pytest.fixture
def sent(tmp_path):
    """A workspace of somebody who changed from F-1 to H-1B on October 1, 2025, and what the return did."""
    profile, interview = plain()
    alien(profile, interview, [("F-1", "student", "2021-08-15", "2025-09-30"), ("H-1B", None, "2025-10-01", None)])
    interview["return_answers"] |= {f"taxpayer.{k}": v for k, v in {
        "worked_outside_us": False, "first_year_choice": "make", "first_year_choice_last_year": False, "nonresident_period_wages": "0",
        "nonresident_period_withholding": "0", "nonresident_period_state_tax": "0"}.items()}
    ws = Workspace.open(tmp_path, 2025)
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    create_document(ws, kind="W-2", payer="Example Systems", boxes=W2)

    def store(form, day=None):
        main = {"1040": "f1040", "1040-NR": "f1040nr"}[form]
        record = save_filed_return(ws, {"form": form, "filing_status": "single", "lines": {
            main: {"1a": {"state": "amount", "amount": "68000"}}}}, revision=ws.filed_revision())
        save_history(ws, {"filed_on": day}, revision=record.revision, today=TODAY)
        return checkup_facts(ws, today=TODAY), {q.id: q for q in return_questions(ws, today=TODAY).questions}
    return ws, store


def test_the_stored_return_decides_what_is_asked(sent):
    ws, store = sent
    given = checkup_facts(ws, today=TODAY)
    assert (given.choice_sent, given.first_year_choice, given.facts.answers["taxpayer.first_year_choice"]) == (None, "make", "make")
    for form, day, state, left, asked in (
            ("1040", "2026-06-02", "made", "make", True), ("1040", None, "made", "make", True),
            ("1040", "2026-06-01", "too_early", "do_not_make", True), ("1040-NR", "2026-04-08", "closed", "do_not_make", None)):
        given, questions = store(form, day)
        assert (given.choice_sent, given.first_year_choice, given.problems) == (state, left, [])
        assert given.facts.answers["taxpayer.first_year_choice"] == left
        assert [n.code for n in given.facts.notes] == (["first_year_choice_closed"] if state == "closed" else [])
        # The answer stays as it was given, for the day somebody corrects the form or the date.
        assert (questions["first_year_choice"].value if asked else questions.get("first_year_choice")) is asked
        assert ws.load_interview()["return_answers"]["taxpayer.first_year_choice"] == "make"
    # The questions hang on the return that is stored: a change of it makes a revision old.
    old = return_questions(ws, today=TODAY).revision
    store("1040", "2026-06-02")
    with pytest.raises(WorkspaceConflictError):
        save_return_answer(ws, question="first_year_choice", person="taxpayer", state="clear", revision=old, today=TODAY)
    # A file nobody can read says nothing here. Its own page does.
    ws.filed_path.write_text("{", encoding="utf-8")
    assert checkup_facts(ws, today=TODAY).choice_sent is None


def test_a_choice_the_days_do_not_allow(sent):
    # Away from October 20 to November 20: 19 and 41 days in a row. From November 21 the 41 days are 31 in a row and all of
    # the rest, so the choice is open. Away from December 10 to 20 too, no 31 days are left, and it is not.
    ws, store = sent
    interview = ws.load_interview()
    for trips, state in (([("2025-10-20", "2025-11-20")], "made"), ([("2025-10-20", "2025-11-20"), ("2025-12-10", "2025-12-20")], "not_open")):
        interview["presence"]["taxpayer"] |= {"trips": [{"left": a, "returned": b} for a, b in trips], "no_trips": False}
        ws.save_answers(interview=interview)
        given, questions = store("1040", "2026-07-20")
        assert (given.choice_sent, given.problems, questions["first_year_choice"].value) == (state, [], True)
        found = run(filed(l1a=68000), given, FilingHistory(filed_on=date(2026, 7, 20)))
        assert found.form_check.conditions[:1] == ([] if state == "made" else ["first_year_choice_not_open"])
        assert found.computed.form == ("1040" if state == "made" else "1040-NR")


# ── the form, for people whose year is no plain one ──────────────────────────
def test_the_year_somebody_left_has_its_own_name(tmp_path):
    # On H-1B since October 2021, gone for good on June 30, 2025: the days say resident, and the year may end that day
    # (Pub. 519 (2025) ch. 1, Last Year of Residency). Everything asked is answered, so "not settled yet" would be wrong.
    profile, interview = plain()
    alien(profile, interview, [("H-1B", None, "2021-10-01", "2025-06-30")], trips=[("2025-06-30", None)])
    ws = Workspace.open(tmp_path, 2025)
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    create_document(ws, kind="W-2", payer="Example Systems", boxes={**W2, "3": "68000", "4": "4216", "5": "68000", "6": "986"})
    given = checkup_facts(ws, today=TODAY)
    found = run(filed(l1a=68000), given).form_check
    assert (found.code, found.filed, found.expected, found.residency) == ("left_before_year_end", "1040", None, None)
    assert [(p.code, p.kind, p.params) for p in found.problems] == [("left_before_year_end", "out_of_scope", {"last_day": "2025-06-30"})]
    # A second gap beside it can be filled, so the year is not settled yet.
    more = [*given.residency_problems, Problem(code="question_open", params={"question": "presence"}, kind="missing")]
    assert run(filed(l1a=68000), given.model_copy(update={"residency_problems": more})).form_check.code == "residency_not_settled"


@pytest.mark.parametrize("filed_on, paid_on, until", [
    (date(2026, 3, 25), None, date(2029, 4, 15)),               # early counts as April 15, 2026. A Sunday: no text moves it
    (date(2026, 8, 3), None, date(2029, 8, 3)),
    (date(2026, 3, 25), date(2027, 11, 3), date(2029, 11, 3)),  # two years after that payment, a Saturday
    (None, None, None),
])
def test_how_long_a_couple_can_still_make_the_choice(filed_on, paid_on, until):
    # Pub. 519 (2025) pp. 12, 13: "within 3 years from the date you filed your original U.S. income tax return or 2 years from the
    # date you paid your income tax for that year, whichever is later".
    paid = [TaxPayment(kind="after_filing", amount=500, paid_on=paid_on)] if paid_on else []
    history = dict(filed_on=filed_on, extended=False, payments=paid)
    sent, late = filed("mfj", l1a=132000, l12e=31500), date(2027, 12, 1)
    given = CheckupFacts(year=2025, residency=Residency(status="resident"), spouse="nonresident")
    without = run(sent, given, FilingHistory(joint_statement=False, **history), late).form_check
    assert without.conditions == ["joint_return_without_statement"] and without.joint_choice_until == until
    assert any("2 years from the date you paid" in c.source for c in without.citations)
    # With the statement, or not said yet, or a couple the choice is not open to: no last day.
    for statement, spouse in ((True, "nonresident"), (None, "nonresident"), (False, "resident")):
        other = run(sent, given.model_copy(update={"spouse": spouse}), FilingHistory(joint_statement=statement, **history), late)
        assert other.form_check.joint_choice_until is None
    away = given.model_copy(update={"residency": Residency(status="nonresident")})
    assert run(sent, away, FilingHistory(joint_statement=False, **history), late).form_check.joint_choice_until is None


def test_an_education_credit_on_form_1040_of_a_nonresident():
    # Instructions for Form 1040-NR (2025) p. 37: "Persons filing Form 1040-NR cannot claim education credits." Wages 9,000 less
    # state tax 150 = 8,850. Row 8,850-8,900, middle 8,875, 10%: 887.50 -> 888. 500 withheld: 388 owed.
    # The return: no tax, 500 + 1,000 refundable credit = 1,500 back. 1,888 for the IRS.
    given = abroad.facts("Kazakhstan", w2(b1="9000", b2="500", b17="150", b16="9000"),
                         w2("t", "Example College", "1098-T", b1="21000", b5="0"))
    lines = dict(l1a=9000, l1z=9000, l9=9000, l11a=9000, l11b=9000, l12e=15750, l14=15750, l25a=500, l25d=500, l29=1000, l32=1000,
                 l33=1500, l34=1500, l35a=1500)
    found = run(filed(**lines), given)
    assert found.form_check.conditions == ["no_standard_deduction_nonresident", "education_credit_not_open"]
    assert found.form_check.education_credit == 1000 and money(found) == (888, 500, -1888)
    assert "education_credit_not_open" in notes(found)
    # The part that only lowers the tax stands on Schedule 3. Both are named together.
    found = run(filed(schedules={"sched_3": {"3": 600, "8": 600}}, **{**lines, "l29": 400}), given)
    assert found.form_check.education_credit == 1000
    # Without a credit on the return, or on the form that fits, there is nothing to name.
    assert run(filed(**{**lines, "l29": 0}), given).form_check.education_credit is None
    resident = CheckupFacts(year=2025, residency=Residency(status="resident"))
    assert run(filed(**lines), resident).form_check.conditions == []


def test_married_on_december_31_and_sent_as_single():
    # Pub. 501 (2025), Marital Status: married for the whole year if married on its last day. Same deduction and brackets as a
    # separate return at 94,000 of wages, so no amount says it.
    sent = filed(l1a=94000, l12e=15750)
    given = CheckupFacts(year=2025, residency=Residency(status="resident"), married=True)
    assert run(sent, given).form_check.conditions == ["married_filed_single"]
    assert run(sent, given.model_copy(update={"married": False})).form_check.conditions == []
    assert run(sent, given.model_copy(update={"married": None})).form_check.conditions == []
    assert run(filed("mfs", l1a=94000), given).form_check.conditions == []


# ── Social Security and Medicare tax ─────────────────────────────────────────
F1 = ("F-1", date(2021, 1, 9), None)
UNTIL_SEPTEMBER = ("F-1", date(2022, 8, 1), date(2025, 9, 30))


def spans(periods):
    return [(p.name, p.start.isoformat(), p.end.isoformat()) for p in periods]


def test_three_amounts_after_a_part_was_given_back():
    # 57,600 of wages: 6.2% = 3,571.20 and 1.45% = 835.20, together 4,406.40. The employer gave 1,500 back: 2,906.40 is open.
    paid = w2(b1="57600", b2="6300", b3="57600", b4="3571.20", b5="57600", b6="835.20")
    for repaid, left, route in (("1500", "2906.40", "ask_employer_first"), ("4406.40", "0", "keep_the_letter")):
        found = fica("nonresident", [F1], document=paid, history=FilingHistory(fica_repaid={"w0": D(repaid)})).fica
        only, = found.findings
        assert (only.withheld, only.repaid, only.amount) == (found.withheld, found.repaid, found.amount) == (D("4406.40"), D(repaid), D(left))
        assert found.route[0] == route and "repaid_more_than_withheld" not in only.conditions
    # More came back than was withheld: one of the two entries is wrong, and the three amounts would not add up.
    over = fica("nonresident", [F1], document=paid, history=FilingHistory(fica_repaid={"w0": D("5000")})).fica.findings[0]
    assert over.amount == 0 and "repaid_more_than_withheld" in over.conditions


def two_employers(part, repaid=()):
    """F-1 until September 30, 2025, H-1B from October 1. Redwood: 42,000, all of it before. Northwind: 30,000 for the whole
    year on paper, with the person's own figures for the time up to September 30."""
    redwood = w2("r", "Redwood Data", b1="42000", b2="3000", b3="42000", b4="2604.00", b5="42000", b6="609.00")
    northwind = w2("n", "Northwind Cloud", b1="30000", b2="2500", b3="30000", b4="1860.00", b5="30000", b6="435.00")
    given = CheckupFacts(
        year=2025, residency=Residency(status="nonresident"), documents=[redwood, northwind],
        statuses=[Period(start=s, end=e, name=n) for n, s, e in (UNTIL_SEPTEMBER, H1B)],
        jobs=[Period(start=JAN1, end=date(2025, 8, 31), name="Redwood Data")])
    return run(filed(form="1040-NR", l1a=72000), given, FilingHistory(fica_parts={"n": part} if part else {}, fica_repaid=dict(repaid)))


def test_an_employer_who_withheld_nothing_in_the_exempt_time():
    # Redwood 2,604 + 609 = 3,213. Northwind by the pay stubs: nothing before October 1, and since then the tax was due.
    found = two_employers(FicaPart(social_security=D(0), medicare=D(0))).fica
    redwood, northwind = found.findings
    assert (redwood.code, redwood.withheld, redwood.amount, redwood.due) == ("withheld_while_exempt", D(3213), D(3213), [])
    assert (northwind.code, northwind.params, northwind.withheld, northwind.amount, northwind.conditions) == (
        "nothing_withheld_while_exempt", {"because": "status_not_exempt"}, None, None, [])
    assert spans(northwind.exempt) == [("F-1", "2025-01-01", "2025-09-30")]
    assert spans(northwind.due) == [("H-1B", "2025-10-01", "2025-12-31")]
    assert (found.withheld, found.repaid, found.amount) == (D(3213), 0, D(3213)) and found.route[0] == "ask_employer_first"
    # With an amount for that time it is asked back too: 3,213 + 620 + 145. While the part is not known there is no total.
    both = two_employers(FicaPart(social_security=D(620), medicare=D(145)), {"n": D(100)}).fica
    assert (both.withheld, both.repaid, both.amount) == (D(3978), D(100), D(3878))
    open_ = two_employers(None).fica
    assert [f.code for f in open_.findings] == ["withheld_while_exempt", "split_needed"]
    assert (open_.withheld, open_.repaid, open_.amount) == (None, None, None)


@pytest.mark.parametrize("own, periods, because, due", [
    # First here on December 28, 2020: 2020 to 2024 were the five exempt years, so 2025 is a resident's.
    ("resident", [("F-1", date(2020, 12, 28), None)], "resident_not_exempt", [("F-1", "2025-01-01", "2025-12-31")]),
    ("nonresident", [("J-2", date(2023, 1, 5), None)], "family_not_exempt", [("J-2", "2025-01-01", "2025-12-31")]),
])
def test_empty_boxes_for_work_the_tax_was_due_on(own, periods, because, due):
    # Pub. 519 (2025) p. 61: "Social security and Medicare taxes will be withheld from your pay for these services if you are
    # considered a resident alien ... even though your nonimmigrant classification ... remains the same."
    found = fica(own, periods, document=w2(b1="41000", b2="3300")).fica
    only, = found.findings
    assert (only.code, only.params, spans(only.due), only.exempt) == ("nothing_withheld_while_due", {"because": because}, due, [])
    # The employer may be right: a student's work for the own school is exempt by another rule (p. 61, Tip).
    assert only.conditions == ["other_exemptions_not_checked"] and (found.code, found.amount, found.route) == (None, 0, [])


@pytest.mark.parametrize("own, status, student, school, code", [
    # Pub. 519 (2025) p. 61, Tip: a student enrolled at the school one works for may be exempt whatever the visa, so empty
    # boxes are what such pay looks like. Form 1098-T of the same school shows both.
    ("resident", "F-1", True, None, "nothing_withheld_student"),
    ("resident", "F-1", True, "Another College", "nothing_withheld_student"),
    ("resident", "F-1", True, "EXAMPLE SYSTEMS, ", "nothing_withheld_at_school"),
    # Practical training is no work for the own school, and the family of a student is no student.
    ("resident", "F-1", False, "Example Systems", "nothing_withheld_while_due"),
    ("nonresident", "J-2", False, None, "nothing_withheld_while_due"),
])
def test_empty_boxes_of_a_student(own, status, student, school, code):
    form = [] if school is None else [w2("t", school, "1098-T", b1="9000", b5="0")]
    given = CheckupFacts(year=2025, residency=Residency(status=own), documents=[w2(b1="31000", b2="1900"), *form],
                         statuses=[Period(start=date(2019, 8, 25), name=status, student=student)])
    only, = run(filed(l1a=31000), given).fica.findings
    conditions = ["other_exemptions_not_checked"] if code == "nothing_withheld_while_due" else []
    assert (only.code, spans(only.due), only.exempt, only.conditions) == (
        code, [(status, "2025-01-01", "2025-12-31")], [], conditions)


def test_which_time_is_a_students(tmp_path):
    # Studies until May 31, practical training from June 1: only the first is a student's.
    profile, interview = plain()
    alien(profile, interview, [("F-1", "student", "2020-12-28", "2025-05-31"), ("F-1", "opt", "2025-06-01", None)])
    ws = Workspace.open(tmp_path, 2025)
    ws.save_answers(profile=profile, interview=interview, expected_revision=None)
    assert [(p.name, p.student) for p in checkup_facts(ws, today=TODAY).statuses] == [("F-1", True), ("F-1", False)]


def test_empty_boxes_in_a_year_that_is_exempt_only_in_part():
    # They fit the time up to September 30. For work after it, the same boxes are a question.
    found = fica("nonresident", [UNTIL_SEPTEMBER, H1B], document=w2(b1="50000", b2="4000")).fica.findings[0]
    assert (found.code, found.params, spans(found.due)) == (
        "nothing_withheld", {"because": "status_not_exempt"}, [("H-1B", "2025-10-01", "2025-12-31")])
    split_year = fica("dual_status", [("J-1", date(2023, 1, 5), None)], document=w2(b1="50000", b2="4000"), starting=date(2025, 7, 1))
    found = split_year.fica.findings[0]
    assert (found.code, found.params, spans(found.due)) == (
        "nothing_withheld", {"because": "resident_not_exempt"}, [("J-1", "2025-07-01", "2025-12-31")])
    ended = fica("nonresident", [UNTIL_SEPTEMBER, H1B], document=w2(b1="50000", b2="4000"), jobs=[(JAN1, date(2025, 8, 31))])
    assert (ended.fica.findings[0].params, ended.fica.findings[0].due) == ({}, [])


@pytest.mark.parametrize("own, periods, code, params", [
    (Residency(status="resident"), [("H-1B", date(2021, 10, 1), None)], "work_visa", {"statuses": ["H-1B"]}),
    # Gone for good on June 30, 2025: the residency is not settled, and that decides nothing here.
    (None, [("H-1B", date(2021, 10, 1), date(2025, 6, 30))], "work_visa", {"statuses": ["H-1B"]}),
    (Residency(status="resident"), [("H-4", date(2021, 10, 1), date(2025, 3, 31)), ("H-1B", date(2025, 4, 1), None)],
     "work_visa", {"statuses": ["H-4", "H-1B"]}),
    # On F-1 until 2023. That time is not in the year.
    (Residency(status="resident"), [("F-1", date(2016, 8, 1), date(2023, 9, 30)), ("H-1B", date(2023, 10, 1), None)],
     "work_visa", {"statuses": ["H-1B"]}),
    (Residency(status="resident", citizen=True), [], "no_such_visa", {}), (Residency(status="resident"), [], "no_such_visa", {}),
    # Pay of a diplomat or of an international organization can be exempt too: nothing is said about whether it was due.
    (Residency(status="nonresident"), [("G-4", date(2021, 10, 1), None)], "no_such_visa", {}),
    (None, [], "residency_not_settled", {}), (None, [("F-1", date(2020, 8, 1), None)], "residency_not_settled", {}),
])
def test_whom_the_check_does_not_concern(own, periods, code, params):
    given = CheckupFacts(year=2025, residency=own, documents=[W2_FICA], statuses=[Period(start=s, end=e, name=n) for n, s, e in periods])
    found = run(filed(l1a=50000), given)
    assert (found.fica.code, found.fica.params, found.fica.findings, found.fica.route) == (code, params, [], [])
    assert ("fica_not_settled" in unable(found)) == (code == "residency_not_settled")


def test_a_student_without_a_form_w2():
    student = CheckupFacts(year=2025, residency=Residency(status="nonresident"), statuses=[Period(start=date(2022, 8, 1), name="F-1")])
    assert run(filed(form="1040-NR"), student).fica.code == "no_form_w2"
    spouse = student.model_copy(update={"documents": [W2_FICA.model_copy(update={"owner": "spouse"})]})
    found = run(filed(form="1040-NR"), spouse)
    assert found.fica.code == "no_form_w2" and "fica_spouse_not_checked" in unable(found)


# ── a scholarship above the tuition ──────────────────────────────────────────
@pytest.mark.parametrize("paid, granted, line, slip, over", [
    ("12000", "30000", None, None, 18000), ("40000", "52000", None, None, 12000),
    ("12000", "12000", None, None, None), ("12000", "11000", None, None, None),
    # The return names a taxable part, or the school judged it on Form 1042-S with code 16.
    ("12000", "30000", 18000, None, None), ("12000", "30000", None, "16", None), ("12000", "30000", None, "20", 18000),
])
def test_a_scholarship_above_the_tuition(paid, granted, line, slip, over):
    # Pub. 970 (2025) p. 6: "You must include in gross income ... Amounts used for incidental expenses, such as room and board."
    documents = [w2(b1="8000", b2="800"), w2("t", "Example University", "1098-T", b1=paid, b5=granted)]
    if slip:
        documents.append(w2("s", "Example University", "1042-S", b1=slip, b2="5000", b3a="00", b7a="0", b10="0"))
    for own, form in (("nonresident", "1040-NR"), ("resident", "1040")):
        given = CheckupFacts(year=2025, residency=Residency(status=own), documents=documents)
        found = run(filed(form=form, l1a=8000, schedules=None if line is None else {"sched_1": {"8r": line}}), given)
        assert [u.params for u in found.unable if u.code == "scholarship_above_tuition"] == (
            [] if over is None else [{"document_id": "t", "amount": over}])


def test_a_kind_without_a_line_is_named_only_when_nothing_was_worked_out():
    # The new figures took Form 1098-T into account, so it is not true that there is no rule for it.
    # Income 100,000 is above the 90,000 where the credits end, so no question is open.
    given = common.facts(common.w2("100000", "15000"), common.form("1098-T", b1="9000", b5="0"))
    assert "document_kind_not_compared" not in unable(run(filed(l1a=100000), given))
    # Without new figures it is only not compared yet. For Form 1099-R there is no rule at all.
    papers = [*given.documents, w2("r", "Example Fund", "1099-R", b1="10")]
    without = CheckupFacts(year=2025, residency=Residency(status="resident"), documents=papers)
    said = [u.params for u in run(filed(l1a=100000), without).unable if u.code == "document_kind_not_compared"]
    assert [(p["document_kind"], p.get("waits")) for p in said] == [("1098-T", True), ("1099-R", None)]


def test_head_of_household_is_not_for_a_nonresident():
    # Pub. 519 (2025) p. 37: "You cannot file as head of household if you are a nonresident alien at any time during the
    # tax year." Form 1040-NR has no box for it, so it can only be on a Form 1040.
    for own, since, conditions in (("nonresident", None, ["head_of_household_nonresident"]), ("resident", None, []),
                                   ("dual_status", date(2025, 6, 1), ["head_of_household_nonresident"])):
        given = CheckupFacts(year=2025, residency=Residency(status=own, starting_date=since))
        assert run(filed("hoh", l1a=60000), given).form_check.conditions == conditions


# ── the reason, in words of its own ──────────────────────────────────────────
MAIN = ("1a", "9", "11a", "12e", "15", "16", "24", "25a", "25d", "33", "34", "37")  # what is typed first


def sent_with(given, *left_out, only=None, status="single", **changes):
    """The computed return as somebody sent it: ``changes`` by form, ``left_out`` schedules, and with ``only`` nothing but
    these lines of the main form given."""
    done = compute_return(given)
    forms = {form: {n: line.amount for n, line in lines.items()} for form, lines in done.forms.items() if form not in left_out}
    for form, lines in changes.items():
        forms[form] = {**forms.get(form, {}), **lines}
    main = forms.pop("f1040" if done.form == "1040" else "f1040nr")
    lines = {f"l{n}": main.get(n, 0) for n in only} if only else {f"l{n}": a for n, a in main.items()}
    return filed(status, done.form, whole=not only, schedules=None if only else forms, **lines)


def causes(result):
    """{line: its reasons}, without the lines that only follow."""
    found = {f"{d.form}.{d.line}": [(r.code, r.params) for r in d.reasons if r.code != "follows"] for d in result.line_diffs}
    return {line: reasons for line, reasons in found.items() if reasons}


def itemizer(wages, state_tax, mortgage="14000", **more):
    return common.facts(common.w2(wages, "50000", b17=state_tax), itemizable_items="yes", mortgage_fully_deductible=True,
                        charity_not_cash=D(0), itemized_amounts={"mortgage_interest": D(mortgage), "charity": D(3000)}, **more)


def test_a_state_tax_limit_lowered_by_income():
    # Schedule A instructions (2025), line 5e worksheet: 40,000 - 30% x (580,000 - 500,000) = 16,000, never below 10,000.
    given = itemizer("580000", "48000")
    result = run(sent_with(given, sched_a={"5e": 40000, "7": 40000, "17": 57000}, f1040={"12e": 57000}), given)
    assert causes(result)["sched_a.5e"] == [("state_tax_limit_reduced", {
        "limit": 16000, "full": 40000, "income": 580000, "threshold": 500000, "over": 80000, "percent": 30, "cut": 24000,
        "lowest": 10000, "half": False})]
    line = next(d for d in result.line_diffs if (d.form, d.line) == ("sched_a", "5e"))
    assert (line.recomputed, line.source.op, [i.line for i in line.source.inputs]) == (16000, "state_tax_limit_reduced", ["5d", "11b"])
    # The words about the limit of earlier years are only for a return that has that limit.
    old = run(sent_with(given, sched_a={"5e": 10000, "7": 10000, "17": 27000}, f1040={"12e": 27000}), given)
    assert causes(old)["sched_a.5e"] == [("state_tax_limit_old", {"limit": 16000, "old": 10000})]
    # The limit is on Schedule A (Form 1040-NR) too, line 1b. All of 15,000 counts.
    nonresident = abroad.facts("Brazil", w2(b1="190000", b2="40000", b16="190000", b17="15000"))
    old = run(sent_with(nonresident, sched_a_nr={"1b": 10000, "8": 10000}, f1040nr={"12": 10000}), nonresident)
    assert causes(old)["sched_a_nr.1b"] == [("state_tax_limit_old", {"limit": 40000, "old": 10000})]
    # A separate return, 290,000: 40,000 - 30% x (290,000 - 250,000) = 28,000, and half of it.
    given = itemizer("290000", "48000", status=common.APART, **common.SEPARATE)
    apart = run(sent_with(given, status="mfs", sched_a={"5e": 20000, "7": 20000, "17": 37000}, f1040={"12e": 37000}), given)
    (code, params), = causes(apart)["sched_a.5e"]
    assert code == "state_tax_limit_reduced" and [params[k] for k in ("limit", "full", "threshold", "cut", "half")] == [
        14000, 40000, 250000, 12000, True]


def test_the_deduction_for_people_65_or_older():
    # Born in 1957: 15,750 + 2,000, and 6,000 on Schedule 1-A line 37. 52,900 - 23,750 = 29,150. Row 29,150-29,200, middle
    # 29,175: 1,192.50 + 12% x 17,250 = 3,262.50 -> 3,263.
    given = common.facts(common.w2("52000", "4300"), common.form("1099-INT", b1="900"), birth_date=date(1957, 3, 10),
                         interest_adjustments=False, **common.NUMBERS, **common.EIC)
    assert common.some(compute_return(given), "f1040", "16") == (3263,)
    told = {"amount": 6000, "each": 6000, "people": 1, "questions": ["taxpayer.birth_date"]}
    without = dict(f1040={"13b": 0, "14": 17750, "15": 35150})
    assert causes(run(sent_with(given, "sched_1a", **without), given))["f1040.13b"] == [("senior_deduction_not_used", told)]
    blank = {"36a": 0, "37": 0, "38": 0}
    assert causes(run(sent_with(given, sched_1a=blank, **without), given))["sched_1a.36a"] == [("senior_deduction_not_used", told)]
    # The form asks for a birth date at that line, so it is one of the things the figure comes from.
    source = compute_return(given).forms["sched_1a"]["36a"].source
    assert [i.question or i.line for i in source.inputs] == ["35", "taxpayer.birth_date"]
    # Only the first lines are given: line 14 is 6,000 short, as much as the one line that says so.
    few = filed(whole=False, l1a=52000, l9=52900, l11a=52900, l12e=17750, l14=17750, l15=35150)
    assert causes(run(few, given))["f1040.14"] == [("senior_deduction_not_used", {**told, "seems": True})]


def test_the_whole_couple_is_65_or_older():
    given = common.facts(common.w2("90000", "9000"), status=common.JOINT, birth_date=date(1957, 3, 10),
                         **{"spouse.birth_date": date(1958, 7, 1)}, **common.NUMBERS, **common.EIC)
    found = causes(run(sent_with(given, "sched_1a", status="mfj", f1040={"13b": 0}), given))["f1040.13b"]
    assert found == [("senior_deduction_not_used", {
        "amount": 12000, "each": 6000, "people": 2, "questions": ["taxpayer.birth_date", "spouse.birth_date"]})]
    # Overtime is missing too: that has no words of its own, so the schedule is named beside it.
    given = common.facts(common.w2("90000", "9000"), status=common.JOINT, birth_date=date(1957, 3, 10), other_items=["overtime_pay"],
                         qualified_overtime=D(4000), **{"spouse.qualified_overtime": D(0)}, **common.NUMBERS, **common.EIC)
    found = causes(run(sent_with(given, "sched_1a", status="mfj", f1040={"13b": 0}), given))["f1040.13b"]
    assert [code for code, _ in found] == ["schedule_not_on_return", "senior_deduction_not_used"] and found[1][1]["amount"] == 6000


def test_dividends_taxed_like_wages():
    # 89,000 + 3,200 + 5,400 - 15,750 = 81,850. All of it at the ordinary rates: row 81,850-81,900, middle 81,875:
    # 5,578.50 + 22% x 33,400 = 12,926.50 -> 12,927. With 4,100 at 15%: 77,750, middle 77,775: 5,578.50 + 22% x 29,300 =
    # 12,024.50 -> 12,025, and 615: 12,640.
    given = common.facts(common.w2("89000", "12500"), common.form("1099-INT", b1="3200"), common.form("1099-DIV", b1a="5400", b1b="4100"),
                         interest_adjustments=False, dividend_adjustments=False, foreign_trust=False)
    assert common.some(compute_return(given), "f1040", "16") == (12640,)
    ordinary = run(sent_with(given, f1040={"16": 12927}), given)
    assert causes(ordinary)["f1040.16"] == [("preferential_rates_not_used", {"expected": 12640, "kinds": ["qualified_dividends"]})]
    assert "f1040.16" not in causes(run(sent_with(given, f1040={"3a": 0, "16": 12927}), given))  # it follows from line 3a
    # The brackets of a head of household: 77,775 is 1,700 + 12% x 47,850 + 22% x 12,925 = 10,285.50 -> 10,286, and 615: 10,901.
    head = run(sent_with(given, status="hoh", f1040={"16": 10901}), given)
    assert causes(head)["f1040.16"] == [("filing_status_differs", {"filed": "head_of_household", "expected": "single"})]
    # A gain of 5,000 on shares held for years counts the same way: 78,250, middle 78,275: 5,578.50 + 22% x 29,800 = 12,134.50
    # -> 12,135. With 5,000 at 15%: 73,250, middle 73,275: 5,578.50 + 22% x 24,800 = 11,034.50 -> 11,035, and 750: 11,785.
    given = common.facts(common.w2("89000", "12500"), common.sale(5000), sales_adjustments=False, sold_employer_stock=False)
    gain = run(sent_with(given, f1040={"16": 12135}), given)
    assert causes(gain)["f1040.16"] == [("preferential_rates_not_used", {"expected": 11785, "kinds": ["long_term_gain"]})]


def test_the_smaller_of_the_two_deductions():
    # 4,900 of state tax and 9,000 on a home: 13,900, and 15,750 was open.
    given = common.facts(common.w2("95000", "12300", b17="4900"), itemizable_items="yes", mortgage_fully_deductible=True,
                         itemized_amounts={"mortgage_interest": D(9000)})
    less = {"5a": 4900, "5d": 4900, "5e": 4900, "7": 4900, "8a": 9000, "8e": 9000, "10": 9000, "17": 13900}
    found = causes(run(sent_with(given, sched_a=less, f1040={"12e": 13900}), given))
    assert found["f1040.12e"] == [("standard_deduction_larger", {"itemized": 13900, "expected": 15750})]
    # More than the standard deduction, by papers nobody entered here: not smaller, so nothing is said about size.
    found = causes(run(sent_with(given, sched_a={**less, "11": 6000, "14": 6000, "17": 19900}, f1040={"12e": 19900}), given))
    assert found["f1040.12e"] == [("itemized_on_return", {})]
    # The other way round: 12,000 + 9,000 = 21,000 was open.
    given = common.facts(common.w2("95000", "12300", b17="12000"), itemizable_items="yes", mortgage_fully_deductible=True,
                         itemized_amounts={"mortgage_interest": D(9000)})
    found = causes(run(sent_with(given, "sched_a", f1040={"12e": 15750}), given))
    assert found["f1040.12e"] == [("itemized_deduction_larger", {"standard": 15750, "expected": 21000})]


def family(*kids, wages="86350", withheld="5000"):
    return common.facts(common.w2(wages, withheld), status=common.JOINT, kids=kids, **common.of("each", len(kids), **common.HOME),
                        **common.NUMBERS, **common.NO_HELP)


MAYA = {"expected": 2200, "children": 1, "child_amount": 2200, "others": 0, "other_amount": 500, "cut": 0, "limit": None,
        "persons": ["dependent_1"]}


def test_a_child_tax_credit_below_what_the_child_gives():
    # 86,350 - 31,500 = 54,850. Row 54,850-54,900, middle 54,875: 2,385 + 12% x 31,025 = 6,108. For Maya 2,200: 3,908.
    given = family(common.child())
    assert common.some(compute_return(given), "f1040", "16", "19", "24") == (6108, 2200, 3908)
    # 2,000 was the amount for 2024. The credit of a dependent who is no child under 17 is 500.
    for amount, used in ((2000, 2000), (500, 500), (1234, None), (0, None)):
        found = causes(run(sent_with(given, "sched_8812", status="mfj", f1040={"19": amount}), given))
        assert found["f1040.19"] == [("child_credit_lower", {"on_return": amount, "used": used, **MAYA})]
    # Line 19 was not given: total tax is higher by just what 2,000 instead of 2,200 makes, or by all of the credit.
    for amount, used, tax in ((2000, 2000, 4108), (0, None, 6108)):
        only = sent_with(given, only=MAIN, status="mfj", f1040={"24": tax})
        assert causes(run(only, given))["f1040.24"] == [("child_credit_lower", {"on_return": amount, "used": used, **MAYA, "seems": True})]
    # On Schedule 8812 itself it is line 5.
    lines = {"5": 2000, "8": 2000, "12": 2000, "14": 2000}
    found = causes(run(sent_with(given, status="mfj", sched_8812=lines, f1040={"19": 2000}), given))
    assert found == {"sched_8812.5": [("child_credit_lower", {"on_return": 2000, "used": 2000, **MAYA})]}
    # Any other amount says nothing about the child.
    found = causes(run(sent_with(given, only=MAIN, status="mfj", f1040={"24": 4000}), given))
    assert [code for code, _ in found["f1040.24"]] == ["lines_not_given"]


def test_a_child_tax_credit_for_several():
    # Two children and a parent: 4,400 + 500. The return has 2 x 2,000 + 500.
    given = family(common.child(), common.child(born=date(2017, 2, 2)), common.child(born=date(1955, 1, 9), relationship="parent"))
    given.answers |= {"dependent_3.income_under_limit": True, "dependent_3.paid_most_support": True}
    assert common.some(compute_return(given), "f1040", "19") == (4900,)
    (code, params), = causes(run(sent_with(given, "sched_8812", status="mfj", f1040={"19": 4500}), given))["f1040.19"]
    assert code == "child_credit_lower" and params["used"] == 2000 and (params["children"], params["others"]) == (2, 1)
    assert params["persons"] == ["dependent_1", "dependent_2", "dependent_3"]


def test_the_tax_on_investment_income_that_was_forgotten():
    # A couple, wages 400,000 and 20,000 of interest: 1,350 on Form 8959 and 3.8% x 20,000 = 760 on Form 8960; the threshold
    # is 250,000. The return has only the 1,350.
    given = common.facts(common.w2("300000", "50000"), common.w2("100000", "12000", "spouse"), common.form("1099-INT", "joint", b1="20000"),
                         status=common.JOINT, interest_adjustments=False, foreign_trust=False)
    assert common.some(compute_return(given), "sched_2", "11", "12", "21") == (1350, 760, 2110)
    told = ("net_investment_income_tax_missing", {"amount": 760, "threshold": 250000})
    found = causes(run(sent_with(given, "f8960", status="mfj", sched_2={"12": 0, "21": 1350}, f1040={"23": 1350}), given))
    assert found == {"sched_2.12": [told]}
    # Neither schedule was sent. Both taxes are named, each with its amount: together they are all of line 23.
    found = causes(run(sent_with(given, "f8959", "f8960", "sched_2", status="mfj", f1040={"23": 0}), given))
    assert [code for code, _ in found["f1040.23"]] == ["schedule_not_on_return", "net_investment_income_tax_missing"]
    assert (found["f1040.23"][0][1]["about"], found["f1040.23"][1][1]["amount"]) == ("additional_medicare_tax", 760)
    # Below 200,000 of wages only this tax is due, and it is the whole of the schedule.
    given = common.facts(common.w2("190000", "35000"), common.form("1099-INT", b1="20000"), interest_adjustments=False, foreign_trust=False)
    found = causes(run(sent_with(given, "f8960", "sched_2", f1040={"23": 0}), given))
    assert found["f1040.23"] == [("net_investment_income_tax_missing", {"amount": 380, "threshold": 200000})]  # 3.8% x 10,000


def test_an_education_credit_in_a_split_year():
    # Pub. 519 (2025) p. 42: nobody who was a nonresident for a part of the year has this credit, but by the choice of a couple.
    given = split.facts(split.PAID, w2("t", "Example College", "1098-T", b1="9000", b5="0"), nonresident_period_state_tax=D(500))
    found = causes(run(sent_with(given, "f1040nr", f1040={"29": 1000}, sched_3={"3": 1500, "8": 1500}), given))
    assert found["f1040.29"] == [("education_credit_not_open", {"amount": 1000})]
    assert found["sched_3.3"] == [("education_credit_not_open", {"amount": 1500})]


# ── pay that a treaty exempts ────────────────────────────────────────────────
STUDENT_PAY = w2(b1="14200", b2="980", b16="14200", b17="210")


def causes_of(given, *said, without=(), **changes):
    """The causes against the return as it is with the answer ``said[0]``, looked at with the answer ``said[1]``."""
    def with_answer(answer):
        answers = {k: v for k, v in given.answers.items() if k != "taxpayer.treaty_exemption"}
        return given.model_copy(update={"answers": answers if answer is None else {**answers, "taxpayer.treaty_exemption": answer}})
    return causes(run(sent_with(with_answer(said[0]), *without, **changes), with_answer(said[1])))


def test_a_treaty_amount_on_form_1040_nr():
    # Article 20(c) with China, 5,000 a year: 14,200 - 5,000 = 9,200 on line 1a, and 5,000 on line 1k and Schedule OI.
    given = abroad.facts("China", STUDENT_PAY)
    where = ("f1040nr.1a", "f1040nr.1k")
    missing = causes_of(given, None, "claim")
    assert [missing[k] for k in where] == [[("treaty_exemption_not_on_return", {"amount": 5000})]] * 2
    # The other way round: the return has it, and the person says here that they do not claim it, or has not said.
    for said in ("do_not_claim", None):
        told = [("treaty_amount_not_claimed", {"amount": 5000, "answered": said is not None})]
        found = causes_of(given, "claim", said, without=["sched_oi"])
        assert [found[k] for k in where] == [told] * 2
        # With Schedule OI: where the treaty is named, and at the pay. The two totals of exempt pay follow.
        found = causes_of(given, "claim", said)
        assert found["sched_oi.treaty_1.exempt_amount"] == found["f1040nr.1a"] == told
        assert not {"f1040nr.1k", "sched_oi.1e"} & set(found)


def test_a_treaty_amount_that_differs():
    # 4,000 taken off, where the article gives 5,000.
    given = abroad.facts("China", STUDENT_PAY)
    found = causes_of(given, "claim", "claim", f1040nr={"1a": 10200, "1z": 10200, "9": 10200, "11a": 10200, "11b": 10200, "1k": 4000})
    assert found["f1040nr.1a"] == found["f1040nr.1k"] == [("treaty_amount_differs", {"expected": 5000})]


def test_a_treaty_amount_nobody_here_can_give():
    # An H-1B worker is no student: Article 20 ends with the studies. The return took 5,000 off all the same.
    worker = Residency(status="resident", country="China", statuses_in_year=["H-1B"])
    given = common.facts(common.w2("31000", "1900")).model_copy(update={"residency": worker})
    found = causes(run(sent_with(given, sched_1={"8z": -5000, "9": -5000, "10": -5000}, f1040={"8": -5000}), given))
    (code, params), = found["sched_1.8z"]
    assert code == "treaty_amount_not_covered" and params["amount"] == 5000 and params["why"] == "treaty_claim_not_covered"
    # Nothing is said about a treaty that was not read here, or about a citizen.
    for who in (Residency(status="resident", country="Kazakhstan", statuses_in_year=["F-1"]), Residency(status="resident", citizen=True)):
        given = given.model_copy(update={"residency": who})
        found = causes(run(sent_with(given, sched_1={"8z": -5000, "9": -5000, "10": -5000}, f1040={"8": -5000}), given))
        assert not any(code.startswith("treaty") for code, _ in found["sched_1.8z"])


def test_a_treaty_amount_on_schedule_1():
    # Pub. 519 (2025) p. 68: a resident enters it on line 8z. 31,000 - 5,000 - 15,750 = 10,250: tax 1,028, or 1,595 without.
    student = Residency(status="resident", country="China", statuses_in_year=["F-1"])
    given = common.facts(common.w2("31000", "1900")).model_copy(update={"residency": student})
    for said in ("do_not_claim", None):
        told = [("treaty_amount_not_claimed", {"amount": 5000, "answered": said is not None})]
        assert causes_of(given, "claim", said)["sched_1.8z"] == told
        # Only the first lines are given: total income is 5,000 less than the pay, as much as the claim would make.
        few = filed(whole=False, l1a=31000, l9=26000, l11a=26000, l12e=15750, l15=10250, l16=1028, l24=1028, l25a=1900, l25d=1900,
                    l33=1900, l34=872)
        found = run(few, given.model_copy(update={"answers": {**given.answers, **({"taxpayer.treaty_exemption": said} if said else {})}}))
        assert causes(found)["f1040.9"] == [("treaty_amount_not_claimed", {**told[0][1], "seems": True})]
        assert money(found) == (1595, 1900, -567)
    # Claimed here and not on the return: the schedule is only there for this.
    assert causes_of(given, "do_not_claim", "claim")["f1040.8"] == [("treaty_exemption_not_on_return", {"amount": 5000})]


INDIA = {"blind": False, "claimed_as_dependent": False}


def test_the_standard_deduction_of_a_student_from_india():
    # 36,400 with 1,300 of state tax itemized: 35,100, middle 35,125: 1,192.50 + 12% x 23,200 = 3,976.50 -> 3,977; 3,100
    # withheld. With Article 21(2) 36,400 - 15,750 = 20,650, middle 20,675: 1,192.50 + 12% x 8,750 = 2,242.50 -> 2,243.
    given = abroad.facts("India", w2(b1="36400", b2="3100", b17="1300"), **INDIA)
    claim, no = (given.model_copy(update={"answers": {**given.answers, "taxpayer.treaty_standard_deduction": said}})
                 for said in ("claim", "do_not_claim"))
    itemized, standard = sent_with(given), sent_with(claim)
    left = run(itemized, claim)
    assert causes(left)["f1040nr.12"] == [("treaty_standard_deduction_not_used", {"itemized": 1300, "expected": 15750})]
    assert money(left) == (2243, 3100, 1734) and left.with_treaty is None
    # The other way round. Without an answer nothing is owed yet, and both outcomes are there: 877 to pay, or 857 back as sent.
    open_ = run(standard, given)
    assert causes(open_)["f1040nr.12"] == [("treaty_standard_deduction_not_claimed", {"answered": False})]
    assert money(open_) == (3977, 3100, -1734) and open_.totals.still_open is None
    assert "treaty_claim_left_out" in {n.code for n in open_.totals.notes}
    claimed = open_.with_treaty
    assert (claimed.questions, claimed.difference, claimed.code, claimed.recomputed.outcome.amount) == (
        ["taxpayer.treaty_standard_deduction"], 0, "no_difference", 857)
    assert claimed.fits and not run(itemized, given).with_treaty.fits  # one return made the claim, the other did not
    refused = run(standard, no)
    assert causes(refused)["f1040nr.12"] == [("treaty_standard_deduction_not_claimed", {"answered": True})]
    assert refused.with_treaty is None and "treaty_claim_left_out" not in {n.code for n in refused.totals.notes}
    # A claim takes two more answers (i1040nr (2025) pp. 20-21): without them nobody knows what it would bring.
    without = given.model_copy(update={"answers": {k: v for k, v in given.answers.items() if not k.endswith("claimed_as_dependent")}})
    assert run(standard, without).with_treaty is None


def test_the_outcome_with_a_claim_that_nobody_decided_on():
    # Article 20(c), 5,000. Without it: 30,000 - 900 = 29,100, middle 29,125: 1,192.50 + 12% x 17,200 = 3,256.50 -> 3,257;
    # 2,000 withheld, 1,257 owed and paid. With it (test_chinese_student_all_in_the_w2): 2,675, so 675 owed and 582 back.
    given = abroad.facts("China", w2(b1="30000", b2="2000", b16="30000", b17="900"))
    paid = FilingHistory(filed_on=date(2026, 4, 1), refund_received=0, irs_changed=False, amended_before=False,
                         payments=[TaxPayment(kind="with_return", amount=1257, paid_on=date(2026, 4, 1))])
    for facts in (given, given.model_copy(update={"unknown": ["taxpayer.treaty_exemption"]})):  # not answered, or "I don't know"
        found = run(sent_with(given), facts, paid)
        assert money(found) == (3257, 2000, 0) and found.totals.still_open == 0
        claimed = found.with_treaty
        assert (claimed.questions, claimed.recomputed.total_tax, claimed.recomputed.outcome.amount) == (
            ["taxpayer.treaty_exemption"], 2675, 675)
        assert (claimed.difference, claimed.code, claimed.still_open, claimed.fits) == (582, "in_your_favour", 582, False)
    said = given.model_copy(update={"answers": {**given.answers, "taxpayer.treaty_exemption": "do_not_claim"}})
    assert run(sent_with(given), said, paid).with_treaty is None


def test_dividends_at_the_rate_of_a_treaty():
    # China, Article 9: 10% of 3,000 = 300, where 30% is 900. Wages 14,200 besides.
    given = abroad.facts("China", STUDENT_PAY, abroad.slip(id_="s", b1="06", b2="3000", b3a="00", b3b="10", b7a="300"),
                         treaty_exemption="do_not_claim")
    claim, no = (given.model_copy(update={"answers": {**given.answers, "taxpayer.treaty_investment_rates": said}})
                 for said in ("claim", "do_not_claim"))
    lower, usual = sent_with(claim), sent_with(given)
    for facts, refused in ((given, False), (no, True)):
        told = [("treaty_rate_not_claimed", {"percent": 10, "usual": 30, "kind": "dividends", "answered": refused})]
        found = run(lower, facts)
        assert causes(found)["sched_nec.1a.a"] == told and found.totals.difference == -600
        # Line 15 adds up column (c), which nobody typed. It is the same income, and nothing was left out.
        assert {r for line, reasons in causes(found).items() if line.startswith(("sched_nec", "f1040nr.23")) for r, _ in reasons} == {
            "treaty_rate_not_claimed"}
        assert ("treaty_claim_left_out" in {n.code for n in found.totals.notes}) != refused
        # Only the main form is typed: line 23a alone shows the rate.
        main = filed(form="1040-NR", **{f"l{n}": a for n, a in abroad.amounts(compute_return(claim)).items()})
        assert causes(run(main, facts))["f1040nr.23a"] == told
    assert run(usual, given).line_diffs == [] and run(lower, given).with_treaty.difference == 0
    # A country whose treaty is not read here.
    other = abroad.facts("Vietnam", STUDENT_PAY, abroad.slip(id_="s", b1="06", b2="3000", b3a="00", b3b="10", b7a="300"))
    assert causes(run(lower, other))["sched_nec.1a.a"] == [
        ("treaty_rate_not_covered", {"percent": 10, "usual": 30, "kind": "dividends"})]


def test_state_tax_on_wages_that_a_treaty_exempts():
    # i1040nr (2025), p. 1: no "deductions ... that relate to exempt income", and no way to divide them. The state taxed 12,000,
    # 5,000 of it exempt here: 120 x 7,000 / 12,000 = 70. 7,000 - 120 = 6,880, middle 6,875: 687.50 -> 688; 7,000 - 70 = 6,930,
    # middle 6,925: 692.50 -> 693.
    given = abroad.facts("China", w2(b1="7000", b2="700", b16="12000", b17="120"), abroad.slip(b1="20", b2="5000", b3a="04"),
                         treaty_exemption="claim")
    whole = {"1a": 120, "1b": 120, "8": 120}
    main = {"12": 120, "14": 120, "15": 6880, "16": 688, "18": 688, "22": 688, "24": 688, "34": 12, "35a": 12}
    sent = sent_with(given, sched_a_nr=whole, f1040nr=main)
    paid = FilingHistory(filed_on=date(2026, 4, 1), refund_received=12, irs_changed=False, amended_before=False, payments=[])
    found = run(sent, given, paid)
    told = [("state_tax_on_exempt_wages", {"state_tax": 120, "expected": 70, "wages": 7000, "state_wages": 12000})]
    assert causes(found) == {"sched_a_nr.1a": told} and money(found) == (693, 700, -5)
    # It is a reading, so nobody is told to pay the 5, and no draft gives them away.
    assert [n.code for n in found.totals.notes] == ["only_a_reading"]
    assert (found.totals.still_open, found.totals.direction, found.totals.connection) == (None, None, [])
    draft = amendment_draft(found, sent, paid)
    assert [m.code for m in draft.missing] == ["only_a_reading"] and draft.result is None
    # Only the main form was typed.
    alone = filed(form="1040-NR", **{f"l{n}": a for n, a in {**abroad.amounts(compute_return(given)), **main}.items()})
    assert causes(run(alone, given))["f1040nr.12"] == told
    # Beside a real mistake it is one of two reasons.
    owed = {"25a": 500, "25d": 500, "33": 500, "34": 0, "35a": 0, "37": 188}
    both = run(sent_with(given, sched_a_nr=whole, f1040nr={**main, **owed}), given, paid.model_copy(update={
        "refund_received": 0, "payments": [TaxPayment(kind="with_return", amount=188, paid_on=date(2026, 4, 1))]}))
    assert "only_a_reading" not in {n.code for n in both.totals.notes} and both.totals.still_open == 195


PLAN = {"kinds": ["voluntary_plan"], "boxes": ["14a"]}


def test_a_voluntary_plan_deducted_as_state_tax():
    # Pub. 17 (2025) p. 97: contributions to a voluntary plan aren't deductible. 40,000 - 1,000 = 39,000, middle 39,025: 4,444.50 ->
    # 4,445. The return took 480 more: 38,520, middle 38,525: 1,192.50 + 12% x 26,600 = 4,384.50 -> 4,385. 60 too little.
    given = abroad.facts("Brazil", w2(b1="40000", b2="4500", b14a="VPDI 480.00", b15_state="CA", b17="1000"))
    whole = {"1a": 1480, "1b": 1480, "8": 1480}
    main = {"12": 1480, "14": 1480, "15": 38520, "16": 4385, "18": 4385, "22": 4385, "24": 4385, "34": 115, "35a": 115}
    sent = sent_with(given, sched_a_nr=whole, f1040nr=main)
    paid = FilingHistory(filed_on=date(2026, 4, 1), refund_received=115, irs_changed=False, amended_before=False, payments=[])
    found = run(sent, given, paid)
    told = [("not_state_tax", {"amount": 480, "documents": ["w0"], **PLAN})]
    assert causes(found) == {"sched_a_nr.1a": told} and money(found) == (4445, 4500, -60)
    assert found.totals.still_open == -60 and "only_a_reading" not in {n.code for n in found.totals.notes}
    draft = amendment_draft(found, sent, paid)
    assert draft.missing == [] and (
        "The original return deducted $480 for a voluntary or private insurance plan as state income tax. It is not deductible."
        in draft.explanation)
    # Only the main form was typed.
    alone = filed(form="1040-NR", **{f"l{n}": a for n, a in {**abroad.amounts(compute_return(given)), **main}.items()})
    assert causes(run(alone, given))["f1040nr.12"] == told
    # The return as it should have been, and one that is off by something else.
    assert run(sent_with(given), given).line_diffs == []
    other = run(sent_with(given, sched_a_nr={"1a": 1300, "1b": 1300, "8": 1300}, f1040nr={"12": 1300}), given)
    assert [code for code, _ in causes(other)["sched_a_nr.1a"]] == ["documents_differ"]


def test_a_flat_tax_and_a_plan_on_schedule_a():
    # Box 17 3,000 and SUI 42; beside them LST 52 in box 14 and 48 in a box 19 that is LST too. Line 5a is 3,042.
    paid = common.w2("60000", "7000", b14a="SUI 42.00; LST 52.00", b15_state="PA", b17="3000", b19="48", b20="LST")
    given = common.facts(paid, itemizable_items="yes", mortgage_fully_deductible=True, itemized_amounts={"mortgage_interest": D(14000)})
    assert compute_return(given).forms["f1040"]["12e"].amount == 17042
    flat = lambda amount, *boxes: ("not_state_tax", {  # noqa: E731
        "amount": amount, "documents": ["d0"], "boxes": list(boxes), "kinds": ["flat_local_tax"]})
    for more, told in ((100, flat(100, "19", "14a")), (52, flat(52, "14a")), (48, flat(48, "19"))):
        five, whole = 3042 + more, 17042 + more
        lines = {"5a": five, "5d": five, "5e": five, "7": five, "17": whole}
        assert causes(run(sent_with(given, sched_a=lines, f1040={"12e": whole}), given))["sched_a.5a"] == [told]
        alone = filed(**{f"l{n}": a for n, a in {**common.amounts(compute_return(given)), "12e": whole}.items()})
        assert causes(run(alone, given))["f1040.12e"] == [told]


def test_a_plan_that_made_schedule_a_the_larger_one():
    # 1,700 + 100 + 14,000 = 15,800 on the return. Without the plan 15,700, so the standard deduction of 15,750 is the larger one.
    given = common.facts(common.w2("70000", "9000", b14a="VPDI 100.00", b17="1700"), itemizable_items="yes",
                         mortgage_fully_deductible=True, itemized_amounts={"mortgage_interest": D(14000)})
    lines = {"5a": 1800, "5d": 1800, "5e": 1800, "7": 1800, "8a": 14000, "8e": 14000, "10": 14000, "17": 15800}
    found = causes(run(sent_with(given, sched_a=lines, f1040={"12e": 15800}), given))
    assert found["f1040.12e"] == [("not_state_tax", {"amount": 100, "documents": ["d0"], **PLAN}), ("itemized_on_return", {})]


def test_wa_cares_is_a_reading():
    # 263 for paid leave counts: 40,000 - 263 = 39,737, middle 39,725: 1,192.50 + 12% x 27,800 = 4,528.50 -> 4,529. Nobody has
    # said what the 232 for WA Cares are. The return deducted them: 39,505, middle 39,525: 4,504.50 -> 4,505. No debt, no draft.
    given = abroad.facts("Brazil", w2(b1="40000", b2="4600", b14a="WA PFML 263.00; WA CARES FUND 232.00"))
    whole = {"1a": 495, "1b": 495, "8": 495}
    sent = sent_with(given, sched_a_nr=whole, f1040nr={
        "12": 495, "14": 495, "15": 39505, **dict.fromkeys(("16", "18", "22", "24"), 4505), "34": 95, "35a": 95})
    paid = FilingHistory(filed_on=date(2026, 4, 1), refund_received=95, irs_changed=False, amended_before=False, payments=[])
    found = run(sent, given, paid)
    assert causes(found) == {"sched_a_nr.1a": [("wa_cares_deducted", {"amount": 232, "documents": ["w0"], "boxes": ["14a"]})]}
    assert [n.code for n in found.totals.notes] == ["only_a_reading"] and money(found)[2] == -24
    draft = amendment_draft(found, sent, paid)
    assert [m.code for m in draft.missing] == ["only_a_reading"] and draft.result is None


def test_new_yorks_insurance_is_open():
    # 40,000 - 1,000 = 39,000: 4,445. The return deducted 385.73 more: 1,386, 38,614, middle 38,625: 1,192.50 + 12% x 26,700 =
    # 4,396.50 -> 4,397. The form does not name the insurer, so nobody can say that the 48 are owed.
    paid = dict(b1="40000", b2="4500", b14a="NYSDI 31.20; NYPFL 354.53", b15_state="NY", b17="1000")
    given = abroad.facts("Brazil", w2(**paid))
    whole = {"1a": 1386, "1b": 1386, "8": 1386}
    sent = sent_with(given, sched_a_nr=whole, f1040nr={
        "12": 1386, "14": 1386, "15": 38614, **dict.fromkeys(("16", "18", "22", "24"), 4397), "34": 103, "35a": 103})
    history = FilingHistory(filed_on=date(2026, 4, 1), refund_received=103, irs_changed=False, amended_before=False, payments=[])
    found = run(sent, given, history)
    assert causes(found) == {"sched_a_nr.1a": [(
        "new_york_insurance_deducted", {"amount": 386, "documents": ["w0"], "boxes": ["14a"]})]}
    assert [n.code for n in found.totals.notes] == ["only_a_reading"] and money(found)[2] == -48
    draft = amendment_draft(found, sent, history)
    assert [m.code for m in draft.missing] == ["only_a_reading"] and draft.result is None
    # Only the part for disability on it: 31.
    part = sent_with(given, sched_a_nr={"1a": 1031, "1b": 1031, "8": 1031}, f1040nr={"12": 1031})
    assert causes(run(part, given))["sched_a_nr.1a"] == [(
        "new_york_insurance_deducted", {"amount": 31, "documents": ["w0"], "boxes": ["14a"]})]
    # With the insurer's name the return is right.
    assert run(sent, abroad.facts("Brazil", w2(**paid | {"b14a": paid["b14a"] + "; NYSIF"})), history).line_diffs == []


def test_a_plan_beside_the_share_of_a_treaty():
    # 5,000 of 30,000 is exempt: 750 of the 900 in box 17 count. The return deducted all of it, and the 360 for the plan.
    given = abroad.facts("China", w2(b1="30000", b2="2000", b14a="VPDI 360.00", b16="30000", b17="900"), **abroad.CHINA)
    share = ("state_tax_on_exempt_wages", {"state_tax": 900, "expected": 750, "wages": 25000, "state_wages": 30000})
    plan = ("not_state_tax", {"amount": 360, "documents": ["w0"], **PLAN})
    for amount, told in ((900, [share]), (1260, [share, plan]), (1110, [plan])):
        sent = sent_with(given, sched_a_nr={"1a": amount, "1b": amount, "8": amount}, f1040nr={"12": amount})
        assert causes(run(sent, given))["sched_a_nr.1a"] == told


def test_a_plan_in_a_split_year():
    # 1,500 on Schedule A of the return, 500 on the statement's; the return has the 720 of the plan on its own.
    given = split.facts(w2(b1="60000", b2="6000", b14a="VPDI 720.00", b17="2000"), nonresident_period_state_tax=D(500))
    sent = sent_with(given, "f1040nr", sched_a={"5a": 2220, "5d": 2220, "5e": 2220, "7": 2220, "17": 2220}, f1040={"12e": 2720})
    assert causes(run(sent, given))["sched_a.5a"] == [("not_state_tax", {"amount": 720, "documents": ["w0"], **PLAN})]


def test_a_tax_that_only_another_filing_status_brings():
    # Forms 8959 and 8960: over 250,000 on a joint return, over 125,000 on a separate one. One of the two earns 132,000: 0.9%
    # of 7,000 = 63. The joint return owes none of it, so it left nothing out.
    given = common.facts(common.w2("132000", "22000"), status=common.APART, **common.SEPARATE)
    done = compute_return(given)
    assert done.forms["f1040"]["23"].amount == 63
    own = {f"l{n}": line.amount for n, line in done.forms["f1040"].items()} | {"l23": 0}
    joint = run(filed("mfj", **own | {"l12e": 31500, "l14": 31500, "l15": 100500, "l16": 11938, "l18": 11938, "l22": 11938,
                                      "l24": 11938, "l34": 10062, "l35a": 10062}), given)
    status = [("filing_status_differs", {"filed": "married_filing_jointly", "expected": "married_filing_separately"})]
    assert causes(joint)["f1040.23"] == status
    # On a separate return it is missing.
    (code, params), = causes(run(filed("mfs", **own), given))["f1040.23"]
    assert (code, params["about"]) == ("schedule_not_on_return", "additional_medicare_tax")


def test_pay_that_was_not_compared():
    # Line 1k was not typed, so nothing says whether the wages fit. That is on the list of what is open.
    given = CheckupFacts(year=2025, residency=Residency(status="nonresident"), documents=[STUDENT_PAY])
    found = run(filed(form="1040-NR", whole=False, l1a=14200, l25a=1000), given)
    assert [u.params for u in found.unable if u.code == "document_line_not_read"] == [
        {"check": "wages", "lines": [{"form": "f1040nr", "line": "1k"}]}]
    assert "document_line_not_read" not in unable(run(filed(form="1040-NR", l1a=14200), given))


def test_a_line_that_seems_to_be_left_out():
    # 900 of interest is on no line that was given, and total income is lower by just that.
    given = common.facts(common.w2("52000", "4300"), common.form("1099-INT", b1="900"), interest_adjustments=False)
    few = filed(whole=False, l1a=52000, l9=52000, l11a=52000, l12e=15750, l15=36250)
    (code, params), = causes(run(few, given))["f1040.9"]
    assert code == "line_left_out" and params["seems"] is True
    assert (params["form"], params["line"], params["amount"], params["documents"]) == ("f1040", "2b", 900, ["d1"])
    # Two amounts of 900 fit equally well, so none is named.
    given = common.facts(common.w2("52000", "4300"), common.form("1099-INT", b1="900"), common.form("1099-DIV", b1a="900"),
                         interest_adjustments=False, dividend_adjustments=False)
    assert [code for code, _ in causes(run(few.model_copy(), given))["f1040.9"]] == ["lines_not_given"]


def test_a_treaty_amount_beside_a_scholarship():
    # A scholarship of 12,000 on Form 1042-S (Article 20(b)) and 7,000 of campus pay, 5,000 of it exempt (Article 20(c)): 17,000
    # on line 1k and 2,000 on line 1a. The return has only the scholarship there.
    given = abroad.facts("China", w2(b1="7000", b2="300", b16="7000", b17="90"), abroad.slip(b1="16", b2="12000", b3a="04"), **abroad.CHINA)
    assert [abroad.amounts(compute_return(given))[n] for n in ("1a", "1k")] == [2000, 17000]
    told = [("treaty_exemption_not_on_return", {"amount": 5000})]
    found = causes(run(sent_with(given, "sched_oi", f1040nr={"1a": 7000, "1z": 7000, "9": 7000, "11a": 7000, "11b": 7000, "1k": 12000}), given))
    assert found["f1040nr.1a"] == found["f1040nr.1k"] == told
    # The scholarship is missing on line 1k as well: that is another thing, so the line is not put down to the pay alone.
    found = causes(run(sent_with(given, "sched_oi", f1040nr={"1a": 7000, "1z": 7000, "9": 7000, "11a": 7000, "11b": 7000, "1k": 0}), given))
    assert found["f1040nr.1a"] == told and found["f1040nr.1k"] != told


def test_a_child_tax_credit_that_only_follows_the_tax():
    # Two children, 64,500 of pay: 33,000 is taxed. Row 33,000-33,050, middle 33,025: 2,385 + 12% x 9,175 = 3,486. Of 4,400 the
    # tax takes 3,486, and 914 is paid out on line 28.
    given = family(common.child(), common.child(born=date(2017, 2, 2)), wages="64500")
    assert common.some(compute_return(given), "f1040", "16", "19", "28") == (3486, 3486, 914)
    # The return has 1,000 less pay: 32,025 is 2,385 + 12% x 8,175 = 3,366, and 1,034 on line 28. The lines for the children
    # are what its own tax makes them, so nothing is said about the children.
    less = {n: 63500 for n in ("1a", "1z", "9", "11a", "11b")} | {"15": 32000, "16": 3366, "18": 3366, "19": 3366, "28": 1034}
    found = causes(run(sent_with(given, "sched_8812", status="mfj", f1040=less), given))
    assert "f1040.1a" in found and not {"f1040.19", "f1040.28"} & set(found)
    # With 2,000 for a child the tax takes as much, and line 28 has 4,000 - 3,486 = 514.
    told = {"on_return": 514, "expected": 914, "children": 2, "used": 2000, "persons": ["dependent_1", "dependent_2"]}
    found = causes(run(sent_with(given, "sched_8812", status="mfj", f1040={"28": 514}), given))
    assert found["f1040.28"] == [("additional_child_credit_differs", told)]
    # Only the first lines are given: payments are 400 lower.
    done = common.amounts(compute_return(given))
    found = causes(run(sent_with(given, only=MAIN, status="mfj", f1040={"33": done["33"] - 400, "34": done["34"] - 400}), given))
    assert found["f1040.33"] == [("additional_child_credit_differs", {**told, "seems": True})]


def test_more_credit_than_the_entered_children_give():
    # One child is entered, and the return has the credit for two.
    found = causes(run(sent_with(family(common.child()), "sched_8812", status="mfj", f1040={"19": 4400}), family(common.child())))
    assert found["f1040.19"] == [("child_credit_higher", {"on_return": 4400, "used": None, **MAYA})]
    # Nobody is entered at all.
    alone = common.facts(common.w2("86350", "5000"), status=common.JOINT, **common.NUMBERS)
    found = causes(run(sent_with(alone, status="mfj", f1040={"19": 2200}), alone))
    assert found["f1040.19"] == [("child_credit_higher", {
        "on_return": 2200, "used": None, **MAYA, "expected": 0, "children": 0, "persons": []})]
    # Entered, but 17 in 2025: the birth date is the reason.
    grown = family(common.child(born=date(2008, 1, 5)))
    found = causes(run(sent_with(grown, "sched_8812", status="mfj", f1040={"19": 2200}), grown))
    assert found["f1040.19"] == [("person_not_counted", {"questions": ["dependent_1.birth_date"]})]


def test_a_child_tax_credit_lowered_for_a_high_income():
    # A couple, 420,000: 20,000 over 400,000, 5% of it is 1,000. 2,200 - 1,000 = 1,200. The return has the whole 2,200.
    given = family(common.child(), wages="420000", withheld="80000")
    assert common.some(compute_return(given), "f1040", "19") == (1200,)
    (code, params), = causes(run(sent_with(given, "sched_8812", status="mfj", f1040={"19": 2200}), given))["f1040.19"]
    assert code == "child_credit_higher" and (params["expected"], params["cut"], params["limit"]) == (1200, 1000, None)


# ── what is typed first ──────────────────────────────────────────────────────
def test_the_facts_decide_which_lines_are_asked_for_first(tmp_path):
    first = {(form, k.line) for form, keys in KEY_LINES.items() for k in keys if k.first}
    known = {(form, k.line) for form, keys in KEY_LINES.items() for k in keys}

    def likely(change=None, *documents, today=TODAY):
        profile, interview = plain()
        if change:
            change(profile, interview)
        ws = Workspace.open(tmp_path / str(len(list(tmp_path.iterdir()))), 2025)
        ws.save_answers(profile=profile, interview=interview, expected_revision=None)
        for kind, boxes in documents:
            create_document(ws, kind=kind, payer="Example", boxes=boxes)
        found = likely_lines(ws, today=today)
        assert found <= known and not found & first  # there is a box for each, and none was first already
        return {line if form == "f1040" else f"{form}.{line}" for form, line in found if form != "f1040nr"}

    def children(*born):
        def change(profile, interview):
            interview.pop("no_dependents")
            profile["household"]["dependents"] = [
                {"name": f"Maya {i}", "relationship": "child", "dob": day, "provenance": TOLD} for i, day in enumerate(born)]
        return change

    assert likely(None, ("W-2", W2)) == set()
    # A child: the line of the credit, and the one where it is paid out. For a dependent of 17 only the first.
    assert likely(children("2016-04-02"), ("W-2", W2)) == {"19", "28"}
    assert likely(children("2008-12-31")) == {"19"}
    # Born before January 2, 1961: Schedule 1-A Part V, line 13b.
    old = "1961-01-01", "1961-01-02"
    assert [likely(lambda p, i, day=day: p["identity"].update(dob=a(day))) for day in old] == [{"13b"}, set()]
    # Papers, each with the line its amount is on.
    assert likely(None, ("1099-INT", {"1": "900.00", "4": "0"})) == {"2b"}
    assert likely(None, ("1099-DIV", {"1a": "500", "1b": "300", "4": "72"})) == {"3a", "3b", "25b"}
    assert likely(None, ("1098-E", {"1": "700"})) == {"10", "sched_1.21"}
    assert likely(None, ("1098-T", {"1": "9000"})) == {"20", "29", "sched_3.3"}
    # More than 200,000 of Medicare wages, with dividends: both taxes of Schedule 2.
    rich = {"1": "260000", "2": "60000", "5": "260000"}
    assert likely(None, ("W-2", rich), ("1099-DIV", {"1a": "500"})) == {"3b", "23", "sched_2.11", "sched_2.12"}
    # What was only ticked counts as well, and so does what was paid in the year.
    assert likely(lambda p, i: i["return_answers"].update({"taxpayer.other_items": ["overtime_pay"]})) == {"13b"}
    assert likely(lambda p, i: p["deductions_and_payments"]["2025"].update(estimated_payments=a("4 x 500"))) == {"26"}
    # A resident student from China can claim Article 20(c) on Schedule 1.
    def student(profile, interview):
        alien(profile, interview, [("F-1", "student", "2019-08-20", None)])
        profile["identity"]["citizenship_country"] = a("China")
    assert likely(student, ("W-2", W2)) == {"8", "sched_1.8z"}
    # With nothing on record nothing is likely, and nothing stops.
    assert likely(lambda p, i: (p.clear(), i.clear())) == set()


def test_tuition_has_no_line_on_a_nonresidents_return():
    given = abroad.facts("Kazakhstan", w2(b1="9000", b2="500"), w2("t", "Example College", "1098-T", b1="21000", b5="0"))
    result = run(sent_with(given), given)
    assert "document_kind_not_compared" not in unable(result) and "education_credit_not_open" in notes(result)
    # On a resident's return the credit hangs on it, and it was not compared.
    given = common.facts(common.w2("68000", "6800"), common.form("1098-T", b1="9000", b5="0"), other_items=["education_costs"],
                         education_expenses=D(9000), foreign_accounts=False)
    shown = run(filed(l1a=68000, l24=6415), CheckupFacts(year=2025, residency=Residency(status="resident"), documents=given.documents))
    assert "document_kind_not_compared" in unable(shown)
