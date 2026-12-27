"""dual_status_wages. Figures are worked by hand. All data is invented."""
from datetime import date
from decimal import Decimal

import pytest
from test_compute_nonresident import (  # noqa: F401 - the fixture works by being imported
    _read_the_law_once,
    amounts,
    codes,
    left_open,
    noted,
    person,
    w2,
)

from taxfill_core import calc, residency
from taxfill_core.compute import nonresident
from taxfill_core.compute.deductions import tentative_minimum_tax
from taxfill_core.compute.engine import law
from taxfill_core.compute.scopes.dual_status_wages import QUESTIONS
from taxfill_core.compute_return import FactDocument, OutOfScope, Residency, ReturnFacts, compute_return

ANSWERS = {
    "birth_date": date(1998, 3, 1), "other_items": [], "marketplace_insurance": False, "foreign_accounts": False,
    "itemizable_items": "none", "estimated_payments": "none", "extension": "no", "prior_year_overpayment_applied": "none",
    "worked_outside_us": False, "nonresident_period_wages": Decimal(20000), "nonresident_period_withholding": Decimal(2000),
}


def arrival():
    """A student until May 31, 2025, then H-1B: June 1 to December 31 is 214 days, a resident from June 1."""
    result = residency.classify(
        [{"status": "F-1", "start": "2022-08-15", "end": "2025-05-31"}, {"status": "H-1B", "start": "2025-06-01", "end": None}],
        {2022: 139, 2023: 365, 2024: 366, 2025: 365}, 2025, first_us_entry="2022-08-15",
        stays=[(date(2022, 8, 15), date(2025, 12, 31))])
    assert result.classification == "dual_status_candidate" and result.definitive
    return Residency(status="dual_status", starting_date=date.fromisoformat(result.residency_starting_date), country="Brazil",
                     statuses_in_year=["F-1", "H-1B"], result=result.model_dump(mode="json"))


def facts(*documents, who=None, status="single", **answers):
    who = who or arrival()
    said = {k: v for k, v in {**ANSWERS, **answers}.items() if v is not None}
    return ReturnFacts(year=2025, form="1040-NR" if who.status == "nonresident" else "1040", filing_status=status,
                       residency=who, documents=list(documents), answers={f"taxpayer.{k}": v for k, v in said.items()})


PAID = w2(b1="60000", b2="6000", b17="2000")


def test_a_box_5_of_zero_is_not_box_1():
    # Pay without Medicare tax (a student's) above the $125,000 of Form 8959 on a separate return: no such tax is due.
    paid = w2(b1="130000", b2="20000", b4="0", b5="0", b6="0")
    assert compute_return(facts(paid, status="married_filing_separately")).form == "1040"
    paid = w2(b1="130000", b2="20000", b4="8060", b5="130000", b6="1885")
    assert codes(facts(paid, status="married_filing_separately")) == {"dual_status_not_covered"}


def test_both_forms():
    # The whole year: 60,000 - 2,000 of state tax = 58,000, no standard deduction. Row 58,000-58,050 at 58,025:
    # 5,578.50 + 22% x (58,025 - 48,475) = 5,578.50 + 2,101 = 7,679.50 -> 7,680. Withheld 6,000: 1,680 owed.
    done = compute_return(facts(PAID, nonresident_period_state_tax=Decimal(500)))
    got = amounts(done)
    assert {k: v for k, v in amounts(done, "f1040").items() if v} == {
        "1a": 60000, "1z": 60000, "9": 60000, "11a": 60000, "11b": 60000, "12e": 2000, "14": 2000, "15": 58000,
        "16": 7680, "18": 7680, "22": 7680, "24": 7680, "25a": 6000, "25d": 6000, "33": 6000, "37": 1680}
    # The statement stops at that part's taxable income and withholding.
    assert got == {"1a": 20000, "1z": 20000, "9": 20000, "11a": 20000, "11b": 20000, "12": 500, "14": 500, "15": 19500,
                   "25a": 2000, "25d": 2000}
    assert (done.form, done.scope_id, done.outcome.kind, done.outcome.amount) == ("1040", "dual_status_wages", "owed", 1680)
    assert "12c" in done.boxes["f1040"]
    assert {form: e["special_processing.other_text"] for form, e in done.entries.items()} == {
        "f1040": "Dual Status Return", "f1040nr": "Dual Status Stmt"}
    assert {"dual_status_paper_only", "dual_status_statement_withholding", "form_8843_goes_with_it"} <= noted(done)


@pytest.mark.parametrize("said, box, open_", [(True, True, False), (False, False, False), (None, False, True), ("unknown", False, True)])
def test_the_box_about_the_main_home(said, box, open_):
    # Form 1040 (2025), p. 1: "Check here if your main home, and your spouse's if filing a joint return, was in the U.S. for more
    # than half of 2025." The instructions (pp. 6 and 13) leave no return out. No amount hangs on it, so it may stay open.
    given = facts(PAID, nonresident_period_state_tax=Decimal(500), main_home_in_us=said if isinstance(said, bool) else None)
    if said == "unknown":
        given.unknown.append("taxpayer.main_home_in_us")
    done = compute_return(given)
    assert done.outcome.amount == 1680 and ("main_home_in_us" in done.boxes["f1040"]) is box  # the amount of test_both_forms
    assert "main_home_in_us" not in done.boxes.get("f1040nr", [])
    assert [n.params for n in done.notes if n.code == "main_home_not_answered"] == (
        [{"questions": ["taxpayer.main_home_in_us"]}] if open_ else [])


@pytest.mark.parametrize("wages, bank, box", [
    ("19103", None, True), ("19104", None, False), ("15000", "4103", True), ("15000", "4104", False), ("60000", None, False)])
@pytest.mark.parametrize("status", ["single", "married_filing_separately"])
def test_below_the_income_limit_the_box_against_the_earned_income_credit(wages, bank, box, status):
    # Instructions for Form 1040 (2025), Step 1, question 1 (p. 40): without a child "is the amount on Form 1040 or 1040-SR, line
    # 11b, less than $19,104"? "No. STOP" names no box. Below it question 4 asks about a nonresident for any part of the year, and
    # p. 44 says: "Otherwise, stop; you can't take the EIC. Check the box on line 27c." That comes before the filing status.
    papers = [w2(b1=wages, b2="1500"), *([interest(b1=bank)] if bank else [])]
    spouse = {"spouse_itemizes": False, "community_property_state": False} if status != "single" else {}
    said = {"nonresident_period_wages": Decimal(5000), "nonresident_period_withholding": Decimal(500), **spouse,
            **({"nonresident_period_interest": Decimal(0), "nonresident_period_other_withholding": Decimal(0),
                "interest_adjustments": False, "foreign_trust": False} if bank else {})}
    done = compute_return(facts(*papers, status=status, **said))
    assert ("27c" in done.boxes["f1040"]) is box and not amounts(done, "f1040").get("27a")
    assert "27c" not in done.boxes.get("f1040nr", [])


def test_the_split_is_asked():
    assert codes(facts(PAID, nonresident_period_wages=None, nonresident_period_withholding=None)) == {
        "nonresident_period_wages", "nonresident_period_withholding", "nonresident_period_state_tax"}
    assert codes(facts(w2(b1="60000", b2="6000"), nonresident_period_wages=Decimal(60001))) == {"facts_contradict"}


def test_refusals():
    plain = w2(b1="60000", b2="6000")
    assert compute_return(facts(plain)).outcome.kind == "owed"
    assert codes(facts(plain, treaty_exemption="claim")) == {"treaty_claim_not_covered"}
    assert codes(facts(plain, status="married_filing_jointly")) == {"filing_status_not_covered"}
    assert codes(facts(plain, itemizable_items="x", itemized_amounts={"charity": Decimal(5)})) == {"item_not_covered"}
    assert codes(facts(w2(b1="210000", b2="6000", b5="210000", b6="3135"))) == {"dual_status_not_covered"}


def test_the_first_year_choice_is_the_persons():
    periods, stays = [{"status": "H-1B", "start": "2025-08-01", "end": None}], (("2025-08-01", "2025-12-31"),)
    who = person("Brazil", periods, (0, 0, 153), stays, following_year_days=300, prior_year_resident=False)
    plain = w2(b1="60000", b2="6000")
    none = {"nonresident_period_wages": Decimal(0), "nonresident_period_withholding": Decimal(0)}
    done = compute_return(facts(plain, who=who, nonresident_period_wages=None, nonresident_period_withholding=None))
    assert (done.scope_id, done.form) == ("nonresident_wages", "1040-NR") and "first_year_choice_available" in noted(done)
    assert codes(facts(plain, who=who, first_year_choice="make", **none)) == {"first_year_choice_last_year"}
    # Resident from August 1. 60,000 taxable, row at 60,025: 5,578.50 + 22% x 11,550 = 8,119.50 -> 8,120. 2,120 owed.
    done = compute_return(facts(plain, who=who, first_year_choice="make", first_year_choice_last_year=False, **none))
    assert (done.scope_id, done.form, done.outcome.amount) == ("dual_status_wages", "1040", 2120)
    assert "first_year_choice_statement_needed" in noted(done)
    early = person("Brazil", periods, (0, 0, 153), stays, following_year_days=20, prior_year_resident=False)
    assert codes(facts(plain, who=early, first_year_choice="make", first_year_choice_last_year=False, **none)) == {
        "first_year_choice_not_available"}


def test_changing_between_the_treaty_claim_and_the_choice():
    # F-1 until September 30, then H-1B: both are open to this person, and answers of the other path stay in the file.
    periods = [{"status": "F-1", "start": "2023-08-15", "end": "2025-09-30"}, {"status": "H-1B", "start": "2025-10-01", "end": None}]
    who = person("China", periods, (139, 366, 365), (("2023-08-15", "2025-12-31"),),
                 following_year_days=300, prior_year_resident=False)
    assert who.status == "nonresident" and who.result["first_year_choice"]["available"]
    own = lambda choice, treaty: {"first_year_choice": choice, "treaty_exemption": treaty}  # noqa: E731
    of_claim = {"wages_while_student": Decimal(40000), "spouse_itemizes": True}
    of_choice = {"nonresident_period_state_tax": Decimal(100),
                 **part(wages=40000, withholding=4000, interest=1, dividends=1, qualified_dividends=1, other_withholding=1)}
    assert set(of_choice) == set(nonresident._OF_THE_CHOICE) == {
        q.id for q in QUESTIONS} - {q.id for q in nonresident.QUESTIONS} - {"first_year_choice_last_year"}
    of_choice["first_year_choice_last_year"] = False
    plain = w2(b1="60000", b2="6000")
    nothing = {"nonresident_period_wages": None, "nonresident_period_withholding": None}

    def same(needed, left, on_w2=True):
        clean, given = facts(plain, who=who, **needed), facts(plain, who=who, **{**needed, **left})
        if on_w2:
            given.answers[f"{plain.id}.student_wages_on_w2"] = Decimal(40000)
        else:
            given.unknown.append(f"{plain.id}.student_wages_on_w2")
        done = compute_return(clean)
        assert compute_return(given).model_dump() == done.model_dump()
        return done.scope_id, done.outcome.amount

    # The choice: 60,000 taxable, 8,120 of tax, 2,120 owed.
    made = {**own("make", "do_not_claim"), "first_year_choice_last_year": False, **part(wages=40000, withholding=4000)}
    assert same(made, of_claim) == same(made, of_claim, on_w2=False) == ("dual_status_wages", 2120)
    # Back on Form 1040-NR: the same tax without the claim, and 5,000 less income with it: 55,000, row at 55,025:
    # 5,578.50 + 22% x 6,550 = 7,019.50 -> 7,020. 1,020 owed.
    assert same({**nothing, **own("do_not_make", "do_not_claim")}, of_choice) == ("nonresident_wages", 2120)
    claimed = {**nothing, **own("do_not_make", "claim"), "wages_while_student": Decimal(40000)}
    assert same(claimed, of_choice) == ("nonresident_wages", 1020)
    # Both at once is not an answer left over.
    assert codes(facts(plain, who=who, **{**made, "treaty_exemption": "claim"})) == {"treaty_claim_not_covered"}


def test_the_choice_from_the_recorded_days():
    work = {"status": "H-1B", "start": "2025-10-01", "end": None}
    visit = {"status": "B-2 visitor", "start": "2023-03-01", "end": "2024-06-30"}
    said = dict(first_year_choice="make", first_year_choice_last_year=False,
                nonresident_period_wages=Decimal(0), nonresident_period_withholding=Decimal(0))
    paid = w2(b1="30000", b2="3900")

    def who(until, *days, periods=(work,)):
        return person("Brazil", list(periods), days, (("2025-10-01", until),))

    # The day test of 2026 must be met first (Pub. 519 (2025) ch. 1): its own days and a third of the 92 make 183.
    done = compute_return(facts(paid, who=who("2026-07-31", 0, 0, 92), **said))
    assert (done.scope_id, done.form) == ("dual_status_wages", "1040")
    assert codes(facts(paid, who=who("2026-01-20", 0, 0, 92), **said)) == {"first_year_choice_not_available"}
    # Days in 2024 with 2022 not recorded do not settle whether 2024 was a resident year.
    assert codes(facts(paid, who=who("2026-07-31", 100, 90, 92, periods=(visit, work)), **said)) == {"filed_forms"}


# ── Forms 1099 ───────────────────────────────────────────────────────────────
def interest(id_="i", payer="Example Bank", **boxes):
    return FactDocument(id=id_, kind="1099-INT", payer=payer, boxes={k.removeprefix("b"): v for k, v in boxes.items()})


def dividends(id_="d", payer="Example Broker", **boxes):
    return FactDocument(id=id_, kind="1099-DIV", payer=payer, boxes={k.removeprefix("b"): v for k, v in boxes.items()})


def part(**amounts_):
    return {f"nonresident_period_{k}": Decimal(v) for k, v in amounts_.items()}


ORDINARY = {
    "interest_adjustments": False, "dividend_adjustments": False, "foreign_trust": False, "dividends_from_us_companies": True,
    "interest_from_bank_deposits": True, "nonresident_period_state_tax": Decimal(500)}


def some(done, form, *names):
    return tuple(amounts(done, form).get(n) for n in names)


def test_interest_and_dividends_in_both_parts_of_the_year():
    # Interest 400, 150 of it before June 1. Dividends 1,000 (600 qualified), 300 (200) of them before.
    # The return: 60,000 + 250 + 700 = 60,950; less 2,000 of state tax = 58,950. Of that 400 is qualified: 58,550 at the
    # ordinary rates, row at 58,575: 5,578.50 + 22% x 10,100 = 7,800.50 -> 7,801; the 400 is above 48,350, so 15% = 60.
    # 7,861. Schedule NEC: 300 x 30% = 90 on Schedule 2 line 17o. 7,951 in all; 6,000 withheld; 1,951 owed.
    given = facts(PAID, interest(b1="400"), dividends(b1a="1000", b1b="600"), **ORDINARY,
                  **part(interest=150, dividends=300, qualified_dividends=200))
    done = compute_return(given)
    assert some(done, "f1040", "1a", "2b", "3a", "3b", "9", "12e", "15", "16", "23", "24", "25d", "37") == (
        60000, 250, 400, 700, 60950, 2000, 58950, 7861, 90, 7951, 6000, 1951)
    assert amounts(done, "sched_nec") == {"1a.c": 300, "13c": 300, "14c": 90, "15": 90}
    assert amounts(done, "sched_2") == {"17o": 90, "18": 90, "21": 90}
    # The statement has no interest and no dividends among the income connected with work: 20,000 - 500.
    assert {k: v for k, v in amounts(done).items() if v} == {
        "1a": 20000, "1z": 20000, "9": 20000, "11a": 20000, "11b": 20000, "12": 500, "14": 500, "15": 19500,
        "23a": 90, "23d": 90, "24": 90, "25a": 2000, "25d": 2000}
    assert (some(done, "sched_a", "5a", "17"), some(done, "sched_a_nr", "1a", "8")) == ((1500, 1500), (500, 500))
    assert {"interest_not_taxed", "payer_form_fits_now", "dual_status_paper_only"} <= noted(done)
    for form, name, question in (("f1040", "2b", "interest"), ("f1040", "3b", "dividends"), ("sched_nec", "1a.c", "dividends"),
                                 ("f1040", "3a", "qualified_dividends")):
        found = done.forms[form][name].source
        assert found.op == "period_share" and f"taxpayer.nonresident_period_{question}" in {r.question for r in found.inputs}


def test_school_costs_bring_no_credit_in_a_split_year():
    # i1040nr (2025) p. 14: a dual-status taxpayer "can't take ... any education credit". The figures of test_both_forms.
    school = FactDocument(id="t", kind="1098-T", payer="Example University", boxes={"1": "9000", "5": "12000"})
    said = {"nonresident_period_state_tax": Decimal(500), "other_items": ["education_costs"], "education_expenses": Decimal(4000)}
    done = compute_return(facts(PAID, school, **said))
    assert some(done, "f1040", "16", "24", "37") == (7680, 7680, 1680) and "f8863" not in done.forms
    assert {"education_credit_not_open", "scholarship_above_tuition"} <= noted(done)


def test_which_part_the_income_belongs_to_is_asked():
    docs = PAID, interest(b1="400", b4="96"), dividends(b1a="1000", b1b="600")
    assert codes(facts(*docs, **ORDINARY)) == {"nonresident_period_interest", "nonresident_period_dividends"}
    # Then what is divided too, and only what is.
    assert codes(facts(*docs, **ORDINARY, **part(interest=0, dividends=300))) == {
        "nonresident_period_qualified_dividends", "nonresident_period_other_withholding"}
    done = compute_return(facts(*docs, **ORDINARY, **part(interest=0, dividends=0)))
    assert some(done, "f1040", "2b", "3a", "3b", "25b", "25d") == (400, 600, 1000, 96, 6096)
    assert "sched_nec" not in done.forms and "25b" not in amounts(done)
    # Nothing of it in the nonresident part: nothing about that part is asked.
    plain = {k: v for k, v in ORDINARY.items() if k not in ("dividends_from_us_companies", "interest_from_bank_deposits")}
    assert compute_return(facts(*docs, **plain, **part(interest=0, dividends=0))) == done
    for wrong in (part(interest=401, dividends=0, other_withholding=0), part(interest=0, dividends=300, qualified_dividends=301, other_withholding=0),
                  part(interest=0, dividends=700, qualified_dividends=200, other_withholding=0)):  # 400 qualified of 300
        assert codes(facts(*docs, **ORDINARY, **wrong)) == {"facts_contradict"}


def test_all_of_it_before_the_starting_date():
    # China, Article 9(2): 10% when claimed. 1,000 x 10% = 100. Taxable 58,000 as in test_both_forms: 7,680. 7,780 in all.
    # Withheld 6,000 and 240 by the broker: 1,540 owed.
    who = arrival().model_copy(update={"country": "China"})
    docs = PAID, interest(b1="400"), dividends(b1a="1000", b1b="600", b4="240")
    said = {**ORDINARY, **part(interest=400, dividends=1000), "main_home_in_us": True}
    done = compute_return(facts(*docs, who=who, **said))  # not decided: 30%, as without the claim
    assert some(done, "f1040", "23") == (300,) and left_open(done) == {"treaty_not_claimed": ["taxpayer.treaty_investment_rates"]}
    done = compute_return(facts(*docs, who=who, treaty_investment_rates="claim", **said))
    assert some(done, "f1040", "2b", "3a", "3b", "9", "16", "23", "24", "25b", "25d", "37") == (
        None, None, None, 60000, 7680, 100, 7780, 240, 6240, 1540)
    assert amounts(done, "sched_nec") == {"1a.a": 1000, "13a": 1000, "14a": 100, "15": 100}
    assert some(done, "f1040nr", "25a", "25b", "25d") == (2000, 240, 2240)
    assert next(n.params for n in done.notes if n.code == "dual_status_statement_withholding") == {"amount": 2240}
    done = compute_return(facts(*docs, who=who, treaty_investment_rates="do_not_claim", **said))
    assert some(done, "f1040", "23") == (300,) and "treaty_rates_not_claimed" in noted(done)


def test_schedule_b_of_the_resident_part():
    # 2,000 of interest, 200 of it before: 1,800 is over 1,500, so Schedule B lists it.
    said = {**ORDINARY, **part(interest=200)}
    done = compute_return(facts(PAID, interest(b1="2000"), **said))
    assert some(done, "sched_b", "interest_1.amount", "2", "4") == (1800, 1800, 1800) and some(done, "f1040", "2b") == (1800,)
    assert done.forms["sched_b"]["interest_1.amount"].source.op == "period_share"
    # Two banks and one answer for both: the schedule needs each one's part.
    two = PAID, interest(b1="1000"), interest("j", "Other Bank", b1="1000")
    assert codes(facts(*two, **said)) == {"schedule_b_not_covered"}
    done = compute_return(facts(*two, **{**said, **part(interest=0)}))
    assert some(done, "sched_b", "interest_1.amount", "interest_2.amount", "4") == (1000, 1000, 2000)
    assert some(compute_return(facts(*two, **{**said, **part(interest=600)})), "f1040", "2b") == (1400,)


@pytest.mark.parametrize(("document", "said", "code"), [
    (interest(b1="400"), {**part(interest=100), "interest_from_bank_deposits": False}, "interest_not_covered"),
    (interest(b3="400"), {**part(interest=400), "foreign_status_certified": False}, "interest_not_covered"),
    (interest(b1="400"), {**part(interest=0), "interest_adjustments": True}, "interest_adjustments_not_covered"),
    (interest(b1="-4"), part(interest=0), "negative_amount"),
    (interest(b1="400", b6="5"), part(interest=0), "box_not_covered"),
    (dividends(b1a="400"), {**part(dividends=100), "dividends_from_us_companies": False}, "dividend_source_not_covered"),
    (dividends(b1a="400", b2a="100"), part(dividends=0), "box_not_covered"),
    (dividends(b1a="400", b1b="401"), part(dividends=0), "facts_contradict"),
    # 60,000 + 150,000 is over 200,000: Form 8960. Only the resident part counts, so before the starting date it is not due.
    (dividends(b1a="150000"), part(dividends=0), "dual_status_not_covered"),
    (FactDocument(id="m", kind="1099-MISC", boxes={"2": "10"}), {}, "document_kind_not_covered"),
])
def test_what_refuses(document, said, code):
    assert code in codes(facts(PAID, document, **{**ORDINARY, **said}))


def test_a_sale_is_refused_because_of_the_two_residencies():
    """Form 1099-B is worked out in a year with one residency. Form 1099-R is not worked out in any."""
    for kind, why in (("1099-B", {"split_year": True}), ("1099-R", {})):
        with pytest.raises(OutOfScope) as stop:
            compute_return(facts(PAID, FactDocument(id="s", kind=kind, boxes={"1d": "10"}), **ORDINARY))
        assert [p.params for p in stop.value.problems if p.code == "document_kind_not_covered"] == [{"document_id": "s", "document_kind": kind, **why}]


def test_the_tax_on_investment_income_covers_the_resident_part_only():
    done = compute_return(facts(PAID, dividends(b1a="150000"), **ORDINARY, **part(dividends=150000)))
    assert some(done, "f1040", "9", "16", "23") == (60000, 7680, 45000)  # 30% of 150,000


def test_a_young_filer_with_investment_income():
    # Form 8615 is for more than 2,700 of unearned income: asked with 3,000 in the resident part, not with 2,000.
    docs = PAID, interest(b1="3000")
    said = {**ORDINARY, "birth_date": date(2003, 3, 1), "full_time_student": True, "earned_over_half_support": False,
            "parent_alive": True}
    assert codes(facts(*docs, **said, **part(interest=0))) == {"child_unearned_income_tax_not_covered"}
    assert amounts(compute_return(facts(*docs, **said, **part(interest=1000))), "f1040")["2b"] == 2000


def test_the_first_year_choice_with_dividends():
    # Resident from August 1. Dividends 500, 200 before: 60,300 taxable, row at 60,325: 5,578.50 + 22% x 11,850 = 8,185.50
    # -> 8,186. Schedule NEC 60. 8,246 - 6,000 = 2,246 owed.
    periods, stays = [{"status": "H-1B", "start": "2025-08-01", "end": None}], (("2025-08-01", "2025-12-31"),)
    who = person("Brazil", periods, (0, 0, 153), stays, following_year_days=300, prior_year_resident=False)
    done = compute_return(facts(
        w2(b1="60000", b2="6000"), dividends(b1a="500"), who=who, first_year_choice="make", first_year_choice_last_year=False,
        **{**ORDINARY, **part(wages=0, withholding=0, dividends=200)}))
    assert (done.scope_id, done.outcome.kind, done.outcome.amount) == ("dual_status_wages", "owed", 2246)
    assert some(done, "f1040", "15", "16", "23") == (60300, 8186, 60)


def test_alternative_minimum_tax_cannot_apply():
    # Form 6251 (2025) adds back the state tax. With dividends the income is at most 200,000 (125,000 separate), where the
    # net investment income tax refuses; state tax is within its limit.
    rule, rates = law(2025).credits.alternative_minimum_tax, law(2025).tax.capital_gains_brackets
    for status, top, limit in (("single", 200000, 40000), ("married_filing_separately", 125000, 20000)):
        for agi in range(0, top + 1, 5000):
            for qualified in range(0, agi + 1, 12500):
                for state in (0, min(limit, agi * 15 // 100)):  # no state withholds more than 15%
                    taxable = max(0, agi - state)
                    regular = calc.tax_with_preferential_rates(taxable, qualified, 0, 0, status, 2025).tax
                    assert regular >= tentative_minimum_tax(
                        rule, rates, status, agi, qualified, max(0, taxable - qualified)), (status, agi, qualified, state)
